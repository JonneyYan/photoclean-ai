"""模糊检测：使用 Laplacian 方差判断照片清晰度"""

import logging
import cv2
import numpy as np

logger = logging.getLogger(__name__)


def detect_blur(path: str, threshold: float = 80.0) -> tuple[bool, float]:
    """
    返回 (is_blurry, variance)
    variance 越低越模糊
    """
    try:
        img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            return False, -1.0

        # 缩放到合理尺寸加速处理
        h, w = img.shape
        if max(h, w) > 1500:
            scale = 1500 / max(h, w)
            img = cv2.resize(img, (int(w * scale), int(h * scale)))

        variance = cv2.Laplacian(img, cv2.CV_64F).var()
        return variance < threshold, round(variance, 2)
    except Exception as e:
        logger.debug(f"模糊检测失败 {path}: {e}")
        return False, -1.0
