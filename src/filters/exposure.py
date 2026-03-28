"""曝光异常检测：过暗 / 过曝"""

import logging

logger = logging.getLogger(__name__)


def detect_exposure(path: str, dark_threshold: int = 30, bright_threshold: int = 230) -> tuple[bool, str, float]:
    """
    返回 (is_abnormal, reason, mean_brightness)
    reason: 'dark' | 'bright' | 'ok'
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
        logger.debug(f"曝光检测失败 {path}: {e}")
        return False, "ok", -1.0
