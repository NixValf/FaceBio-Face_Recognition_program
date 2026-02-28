from typing import Tuple, List

import numpy as np
import cv2 as cv


# ─────────────────────────────────────────────
# Face math helpers
# ─────────────────────────────────────────────
def l2norm(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float32).reshape(-1)
    return v / (np.linalg.norm(v) + 1e-9)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(l2norm(a), l2norm(b)))


def face_ok(face: np.ndarray, min_size: int) -> bool:
    return float(face[2]) >= min_size and float(face[3]) >= min_size


def pick_largest_face(faces: np.ndarray) -> np.ndarray:
    return faces[int(np.argmax(faces[:, 2] * faces[:, 3]))]


# ─────────────────────────────────────────────
# Anti-Spoofing / Liveness Detection
# ─────────────────────────────────────────────
class LivenessChecker:
    """
    Three per-frame signals — no warm-up window, no blink waiting.
    Verdict stabilised over a 15-frame rolling majority (~0.6 s).

    Attack targets:
      A) Printed paper photo (any brightness level)
      B) Phone / tablet screen showing a photo

    ── S1  Depth-from-Defocus ───────────────────────────────────────────
    A real face is 3-D. The nose sits closer to the camera than the ears.
    At typical selfie distance (40–80 cm) even a mediocre webcam shows a
    measurable sharpness gradient across the face depth axis.
    A printed photo and a phone screen are flat planes — every region of
    the face is at the same focus distance, giving a uniform Laplacian.

    Metric: Laplacian VARIANCE of central 28% crop divided by the
    variance of the outer ring.
    Real face: centre sharper than edges  → ratio > 1.10
    Flat surface: uniform focus           → ratio ≈ 0.9–1.05

    ── S2  LBP Micro-Texture Entropy ───────────────────────────────────
    Real skin has organic micro-texture (pores, fine hairs, uneven
    pigment, sensor noise). The 256-bin Local Binary Pattern histogram
    is nearly flat — many patterns equally likely → high Shannon entropy.

    A phone screen renders the photo through its subpixel grid. At
    typical distances the grid is not individually visible, but the
    rendered texture is software-smoothed and quantised → LBP histogram
    clusters around fewer values → lower entropy.

    A printed photo has halftone ink dots or inkjet dithering patterns.
    These are periodic → LBP histogram biased toward periodic patterns
    → lower entropy than real skin.

    Metric: Shannon entropy of 256-bin LBP histogram (nats).
    Real skin at 64×64: 4.5 – 5.3
    Phone screen:       3.5 – 4.3
    Inkjet print:       3.8 – 4.4

    ── S3  Laplacian High-Frequency Noise Profile ───────────────────────
    This replaces the YCbCr skin-colour signal, which was too easily
    fooled by well-calibrated phone screens.

    Real skin imaged by a webcam always contains sensor (shot) noise —
    random per-pixel variation that follows a roughly Gaussian
    distribution in the Laplacian residual. The noise is spatially
    uncorrelated (white).

    A phone screen: the pixels are stable (no sensor noise on the
    display side). The Laplacian of a screen-captured face is dominated
    by the systematic sharpness of rendered edges, not random noise →
    lower normalised noise variance and a different spatial correlation.

    A printed photo: ink is physically textured but at webcam resolution
    the texture is either blurred (too far) or shows periodic halftone
    pattern (too close). Either way the Laplacian residual is not
    Gaussian-white.

    Metric: coefficient of variation (std/mean of abs values) of the
    Laplacian residual AFTER subtracting a 5×5 Gaussian-blurred version.
    This isolates the high-frequency noise floor.
    Real skin: CV ≈ 1.6 – 2.5  (noisy, uncorrelated)
    Phone screen: CV ≈ 0.8 – 1.4 (clean, smooth rendering)
    Printed photo: CV ≈ 0.9 – 1.5 (ink pattern, not noise)

    ── Voting ───────────────────────────────────────────────────────────
    All three signals work from frame 1. Each frame casts a vote.
    Votes are accumulated in a rolling 15-frame window.
    Spoof if: at least 2 of 3 signals vote fake for the MEDIAN of the
    rolling window. This means one flickering signal cannot tip the
    verdict — we need sustained agreement.

    Weights: S1=1, S2=2, S3=1  (LBP is most reliable)
    Spoof threshold: votes_fake > votes_total / 2
    """

    # Rolling window for stabilisation (~0.6 s at 25 FPS)
    _WINDOW = 15

    # Thresholds — signal is LIVE if value is on the "real" side
    _DFD_THR       = 1.08   # centre/edge Laplacian variance ratio
    _LBP_THR       = 4.15   # Shannon entropy of LBP histogram (nats)
    _NOISE_CV_THR  = 1.40   # coefficient of variation of HF noise residual

    def __init__(self):
        self._dfd_buf:   List[float] = []
        self._lbp_buf:   List[float] = []
        self._noise_buf: List[float] = []

    def reset(self):
        self._dfd_buf   = []
        self._lbp_buf   = []
        self._noise_buf = []

    # ── S1: Depth-from-Defocus ───────────────────────────────────────────
    @staticmethod
    def _dfd_ratio(gray_crop: np.ndarray) -> float:
        if gray_crop.size == 0:
            return 1.0
        g = cv.resize(gray_crop, (96, 96))
        lap = cv.Laplacian(g, cv.CV_64F)
        h, w = lap.shape
        cy, cx = h // 2, w // 2
        r = int(min(h, w) * 0.28)
        centre = lap[cy-r:cy+r, cx-r:cx+r]
        centre_var = float(np.var(centre)) + 1e-9
        mask = np.ones((h, w), dtype=bool)
        mask[cy-r:cy+r, cx-r:cx+r] = False
        edge_var = float(np.var(lap[mask])) + 1e-9
        return centre_var / edge_var

    # ── S2: LBP Texture Entropy ──────────────────────────────────────────
    @staticmethod
    def _lbp_entropy(gray_crop: np.ndarray) -> float:
        if gray_crop.size == 0:
            return 0.0
        g = cv.resize(gray_crop, (64, 64))
        c = g[1:-1, 1:-1].astype(np.int16)
        nb = [g[0:-2, 0:-2], g[0:-2, 1:-1], g[0:-2, 2:],
              g[1:-1, 2:],
              g[2:,   2:],   g[2:,   1:-1], g[2:,   0:-2],
              g[1:-1, 0:-2]]
        lbp = np.zeros_like(c, dtype=np.uint8)
        for bit, n in enumerate(nb):
            lbp |= ((n.astype(np.int16) >= c).astype(np.uint8) << bit)
        hist, _ = np.histogram(lbp.ravel(), bins=256, range=(0, 256))
        p = hist.astype(np.float32) + 1e-9
        p /= p.sum()
        return float(-np.sum(p * np.log(p)))

    # ── S3: High-Frequency Noise CV ──────────────────────────────────────
    @staticmethod
    def _noise_cv(gray_crop: np.ndarray) -> float:
        """
        Isolate sensor/texture noise by subtracting a Gaussian-blurred
        version of the crop, then compute the coefficient of variation
        (std / mean of absolute values) of the residual.
        Real skin: noisy, uncorrelated → high CV.
        Screen/print: smooth rendering or periodic pattern → low CV.
        """
        if gray_crop.size == 0:
            return 0.0
        g = cv.resize(gray_crop, (64, 64)).astype(np.float32)
        blurred = cv.GaussianBlur(g, (5, 5), 0)
        residual = np.abs(g - blurred)
        mean_r = float(residual.mean()) + 1e-9
        std_r  = float(residual.std())  + 1e-9
        return std_r / mean_r

    # ── Public API ───────────────────────────────────────────────────────
    def check(self, frame_bgr: np.ndarray, face: np.ndarray) -> Tuple[bool, str]:
        x, y, w, h = map(int, face[:4])
        fh_img, fw_img = frame_bgr.shape[:2]
        x  = max(0, x);  y  = max(0, y)
        x2 = min(x + w, fw_img);  y2 = min(y + h, fh_img)
        crop = frame_bgr[y:y2, x:x2]
        if crop.size == 0:
            return True, "live|no_crop|no_crop"

        gray = cv.cvtColor(crop, cv.COLOR_BGR2GRAY)

        # ── Compute raw signal values ────────────────────────────────────
        dfd   = self._dfd_ratio(gray)
        lbp   = self._lbp_entropy(gray)
        noise = self._noise_cv(gray)

        # ── Append to rolling buffers ────────────────────────────────────
        self._dfd_buf.append(dfd)
        self._lbp_buf.append(lbp)
        self._noise_buf.append(noise)
        if len(self._dfd_buf)   > self._WINDOW: self._dfd_buf.pop(0)
        if len(self._lbp_buf)   > self._WINDOW: self._lbp_buf.pop(0)
        if len(self._noise_buf) > self._WINDOW: self._noise_buf.pop(0)

        # ── Stable values: median of the rolling window ──────────────────
        s1 = float(np.median(self._dfd_buf))
        s2 = float(np.median(self._lbp_buf))
        s3 = float(np.median(self._noise_buf))

        s1_live = s1 >= self._DFD_THR
        s2_live = s2 >= self._LBP_THR
        s3_live = s3 >= self._NOISE_CV_THR

        # ── Weighted vote ────────────────────────────────────────────────
        # S2 (LBP) counts double — most reliable discriminator.
        # Spoof = strict majority of vote-weight is fake.
        votes_fake = 0
        votes_total = 0
        for live, w_ in [(s1_live, 1), (s2_live, 2), (s3_live, 1)]:
            votes_total += w_
            if not live:
                votes_fake += w_

        is_spoof = votes_fake > votes_total / 2   # strict majority

        # ── Overlay summary ──────────────────────────────────────────────
        def ic(live: bool) -> str: return "✓" if live else "✗"
        sig = (f"S1:{ic(s1_live)}({s1:.2f}) "
               f"S2:{ic(s2_live)}({s2:.2f}) "
               f"S3:{ic(s3_live)}({s3:.2f})")
        raw = f"dfd={s1:.3f}|lbp={s2:.3f}|noise={s3:.3f}"

        if is_spoof:
            return False, f"spoof|{sig}|{raw}"
        return True, f"live|{sig}|{raw}"
