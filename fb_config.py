import os
import json

# ─────────────────────────────────────────────
# Paths / Config
# ─────────────────────────────────────────────
APP_DIR    = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(APP_DIR, "models")

YUNET = os.path.join(MODELS_DIR, "face_detection_yunet_2023mar.onnx")
SFACE = os.path.join(MODELS_DIR, "face_recognition_sface_2021dec.onnx")

CFG_FILE = os.path.join(APP_DIR, "config.json")
DB_PATH  = os.path.join(APP_DIR, "app.db")

_CFG_DEFAULTS: dict = {
    "threshold":       0.75,
    "stable_frames":   5,
    "cooldown_seconds": 300,
    "enroll_samples":  20,
    "min_face_size":   80,
    # Resolution: 640x480 is the sweet spot — YuNet/SFace operate on
    # 112x112 aligned crops regardless of source resolution, so 1280x720
    # just wastes decode + inference time with zero accuracy gain.
    "camera_width":    640,
    "camera_height":   480,
    # Target FPS cap — prevents burning CPU at 60+ FPS when 25 is plenty.
    # Liveness warmup improves at higher FPS (fewer seconds to reach
    # the required frame counts). 25 FPS is a good balance.
    "target_fps":      25,
}


def load_cfg() -> dict:
    cfg = dict(_CFG_DEFAULTS)
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg


def save_cfg(cfg: dict):
    tmp = CFG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CFG_FILE)


CFG = load_cfg()
