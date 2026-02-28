import os
import time
import threading
from dataclasses import dataclass, field
from typing import Optional, Dict, Tuple, List

import numpy as np
import cv2 as cv

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from fb_config import CFG, YUNET, SFACE
from fb_storage import Storage
from fb_liveness import LivenessChecker, l2norm, face_ok, pick_largest_face


# ─────────────────────────────────────────────
# Detection result dataclass
# ─────────────────────────────────────────────
@dataclass
class Det:
    x: int; y: int; w: int; h: int
    name: str
    best: str
    score: float
    thr: float
    sid: Optional[str]
    recognized: bool
    live: bool = True
    live_reason: str = ""
    match_ok: bool = False
    liveness_warming: bool = False


# ─────────────────────────────────────────────
# Camera / Recognition Thread
# ─────────────────────────────────────────────
class CameraThread(QThread):
    frame_ready     = Signal(QImage, list)
    status          = Signal(str)
    enroll_progress = Signal(int, int)
    enroll_done     = Signal(bool, str)
    new_event       = Signal()   # emitted whenever an attendance event is written to DB

    def __init__(self, storage: Storage):
        super().__init__()
        self.storage = storage
        self.running = True

        self.threshold    = float(CFG["threshold"])
        self.min_face     = int(CFG["min_face_size"])
        self.stable_frames = int(CFG["stable_frames"])
        self.cooldown     = int(CFG["cooldown_seconds"])
        self.cam_w        = int(CFG.get("camera_width",  640))
        self.cam_h        = int(CFG.get("camera_height", 480))
        self.target_fps   = float(CFG.get("target_fps",  25))
        self.liveness_on  = bool(CFG.get("liveness_enabled", True))

        self._cache_lock = threading.Lock()
        self._emb_cache: Dict = self.storage.embeddings_cache()

        self._seen_count:    Dict[str, int] = {}
        self._last_event_ts: Dict[str, int] = {}

        self._enroll_lock = threading.Lock()
        self._enroll_job: Optional[dict] = None

        self._frame_start = 0.0
        self._fps_last_t  = time.time()
        self._fps_frames  = 0
        self._fps         = 0.0

        self._liveness: Dict[str, LivenessChecker] = {}

    # ── Public controls ───────────────────────
    def reload_cache(self):
        with self._cache_lock:
            self._emb_cache = self.storage.embeddings_cache()

    def set_threshold(self, thr: float):
        self.threshold = float(thr)

    def set_liveness(self, enabled: bool):
        self.liveness_on = enabled

    def stop(self):
        self.running = False

    def start_enroll(self, sid: str, samples: int):
        with self._enroll_lock:
            self._enroll_job = {"sid": sid, "samples": int(samples),
                                "feats": [], "start": time.time()}

    def cancel_enroll(self):
        with self._enroll_lock:
            self._enroll_job = None

    def force_log_event(self, sid: str):
        """Reset the cooldown for a student so the next match immediately fires an event."""
        self._last_event_ts.pop(sid, None)
        self._seen_count.pop(sid, None)

    # ── Match ─────────────────────────────────
    def _best_match(self, feat: np.ndarray) -> Tuple[Optional[str], Optional[str], float]:
        with self._cache_lock:
            items = list(self._emb_cache.items())
        if not items:
            return None, None, 0.0
        feat = l2norm(feat)
        ids  = [sid for sid, _ in items]
        refs = np.stack([l2norm(emb) for _, (_, _, emb) in items])
        scores = refs @ feat
        idx = int(np.argmax(scores))
        sid = ids[idx]
        fio, grp, _ = items[idx][1]
        return sid, fio, float(scores[idx])

    # ── Main loop ─────────────────────────────
    def run(self):
        if not (os.path.exists(YUNET) and os.path.exists(SFACE)):
            self.status.emit("❌  Missing ONNX models in /models")
            return

        cap = cv.VideoCapture(0)
        if not cap.isOpened():
            self.status.emit("❌  Camera not available")
            return

        cap.set(cv.CAP_PROP_FRAME_WIDTH,  self.cam_w)
        cap.set(cv.CAP_PROP_FRAME_HEIGHT, self.cam_h)
        cap.set(cv.CAP_PROP_FPS,          self.target_fps)
        cap.set(cv.CAP_PROP_BUFFERSIZE,   1)

        ok, frame = cap.read()
        if not ok or frame is None:
            self.status.emit("❌  First frame failed")
            cap.release()
            return

        h, w = frame.shape[:2]
        detector   = cv.FaceDetectorYN.create(YUNET, "", (w, h), 0.6, 0.3, 5000)
        recognizer = cv.FaceRecognizerSF.create(SFACE, "")
        prev_size  = (w, h)
        self.status.emit(f"✅  Camera {w}×{h}")

        frame_budget = 1.0 / max(self.target_fps, 1.0)
        self._fps_last_t = time.time()

        while self.running:
            frame_start = time.time()

            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            # ── FPS measurement (1-second rolling window) ──────────────
            self._fps_frames += 1
            now = time.time()
            elapsed_since_fps_update = now - self._fps_last_t
            if elapsed_since_fps_update >= 1.0:
                self._fps = self._fps_frames / elapsed_since_fps_update
                self._fps_frames = 0
                self._fps_last_t = now

            h, w = frame.shape[:2]
            if (w, h) != prev_size:
                detector.setInputSize((w, h))
                prev_size = (w, h)

            # ── Enroll pass ───────────────────
            with self._enroll_lock:
                job = self._enroll_job

            if job is not None:
                _, fs = detector.detect(frame)
                if fs is not None:
                    face = pick_largest_face(fs)
                    if face_ok(face, self.min_face):
                        aligned = recognizer.alignCrop(frame, face)
                        feat    = recognizer.feature(aligned)
                        job["feats"].append(l2norm(feat))
                        self.enroll_progress.emit(len(job["feats"]), job["samples"])

                if len(job["feats"]) >= job["samples"]:
                    mean = l2norm(np.mean(np.stack(job["feats"]), axis=0))
                    self.storage.set_embedding(job["sid"], mean)
                    self.reload_cache()
                    with self._enroll_lock:
                        self._enroll_job = None
                    self.enroll_done.emit(True, "Enroll complete")
                elif (now - job["start"]) > 12:
                    with self._enroll_lock:
                        self._enroll_job = None
                    self.enroll_done.emit(False, "Enroll timeout — no stable face detected")

            # ── Recognition pass ──────────────
            _, faces = detector.detect(frame)
            dets: List[Det] = []

            if faces is not None:
                active_keys = set()

                for f in faces:
                    if not face_ok(f, self.min_face):
                        continue
                    x, y, bw, bh = map(int, f[:4])

                    aligned  = recognizer.alignCrop(frame, f)
                    feat     = recognizer.feature(aligned)
                    sid, fio, score = self._best_match(feat)
                    thr      = self.threshold
                    match_ok = sid is not None and score >= thr

                    live, live_reason = True, "disabled"
                    liveness_warming  = False
                    if self.liveness_on:
                        key = f"{x//80}_{y//80}"
                        active_keys.add(key)
                        if key not in self._liveness:
                            self._liveness[key] = LivenessChecker()
                        live, live_reason = self._liveness[key].check(frame, f)
                        liveness_warming = (
                            live and "warm" in live_reason
                        )

                    if match_ok and fio:
                        name = fio
                    elif not match_ok:
                        name = "UNKNOWN"
                    else:
                        name = "—"
                    best = fio or "—"

                    recognized = match_ok and live and not liveness_warming

                    dets.append(Det(x, y, bw, bh, name, best, score, thr,
                                    sid, recognized, live, live_reason,
                                    match_ok=match_ok,
                                    liveness_warming=liveness_warming))

                    if match_ok and sid and fio:
                        self._seen_count[sid] = self._seen_count.get(sid, 0) + 1
                        t    = int(now)
                        last = self._last_event_ts.get(sid, 0)
                        if (self._seen_count[sid] >= self.stable_frames
                                and (t - last) >= self.cooldown
                                and live
                                and not liveness_warming):
                            self._last_event_ts[sid] = t
                            self._seen_count[sid]    = 0
                            with self._cache_lock:
                                grp = self._emb_cache.get(sid, (None, None, None))[1]
                            lv_status = (
                                "verified" if self.liveness_on else "disabled"
                            )
                            self.storage.add_event(sid, fio, score, grp,
                                                   liveness_status=lv_status)
                            self.new_event.emit()
                    elif not match_ok and sid:
                        self._seen_count[sid] = 0

                stale = [k for k in self._liveness if k not in active_keys]
                for k in stale:
                    del self._liveness[k]

            # ── Status bar update: only when FPS window just reset (~1 Hz) ──
            if elapsed_since_fps_update >= 1.0:
                n_db = len(self._emb_cache)
                self.status.emit(
                    f"📷 {w}×{h}  |  🎞 {self._fps:.1f} fps  |  "
                    f"👤 {n_db} enrolled  |  thr {self.threshold:.2f}"
                    + ("  |  🛡 Liveness ON" if self.liveness_on else "")
                )

            # Emit frame
            rgb  = cv.cvtColor(frame, cv.COLOR_BGR2RGB)
            h2, w2, ch = rgb.shape
            qimg = QImage(rgb.data, w2, h2, ch * w2, QImage.Format_RGB888).copy()
            self.frame_ready.emit(qimg, dets)

            # ── Frame-rate cap ─────────
            elapsed = time.time() - frame_start
            sleep_t = frame_budget - elapsed
            if sleep_t > 0.0005:
                time.sleep(sleep_t)

        cap.release()
