"""Blur detection using Laplacian variance. Supports HEIC/JPEG/PNG via pillow-heif."""

import logging
import numpy as np

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

logger = logging.getLogger(__name__)


def detect_blur(path: str, threshold: float = 80.0) -> tuple[bool, float]:
    """
    Return (is_blurry, variance).
    Lower variance means blurrier. Uses PIL so HEIC is supported.
    Returns (False, -1.0) on read error.
    """
    try:
        from PIL import Image
        from scipy.ndimage import convolve

        with Image.open(path) as img:
            gray = img.convert("L")
            if max(gray.size) > 1500:
                scale = 1500 / max(gray.size)
                gray = gray.resize((int(gray.width * scale), int(gray.height * scale)))
            arr = np.array(gray, dtype=np.float32)

        laplacian = np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], dtype=np.float32)
        lap = convolve(arr, laplacian)
        variance = float(lap.var())
        return variance < threshold, round(variance, 2)
    except Exception as e:
        logger.debug(f"Blur detection failed {path}: {e}")
        return False, -1.0
