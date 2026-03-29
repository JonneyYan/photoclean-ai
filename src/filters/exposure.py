"""Exposure anomaly detection: underexposed (too dark) or overexposed (too bright)."""

import logging

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

logger = logging.getLogger(__name__)


def detect_exposure(path: str, dark_threshold: int = 30, bright_threshold: int = 230) -> tuple[bool, str, float]:
    """
    Return (is_abnormal, reason, mean_brightness).
    reason: 'dark' | 'bright' | 'ok'
    Returns (False, 'ok', -1.0) on read error.
    """
    try:
        from PIL import Image
        import numpy as np

        with Image.open(path) as img:
            img.thumbnail((512, 512))
            gray = img.convert("L")
            arr = np.array(gray, dtype=np.float32)
            mean = float(arr.mean())

        if mean < dark_threshold:
            return True, "dark", round(mean, 1)
        if mean > bright_threshold:
            return True, "bright", round(mean, 1)
        return False, "ok", round(mean, 1)
    except Exception as e:
        logger.debug(f"Exposure detection failed {path}: {e}")
        return False, "ok", -1.0
