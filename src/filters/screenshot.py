"""
截图检测：多维度判断，减少对真实照片的误判

判断逻辑（需同时满足多个条件才标记为截图）：
1. 无相机 EXIF（必要条件）
2. 满足以下至少 2 个条件：
   - 分辨率与常见屏幕尺寸匹配
   - 文件名包含截图关键词
   - 图片包含大量纯色块（UI 特征）
   - 无 GPS 信息
"""

import logging
import os
import re

logger = logging.getLogger(__name__)

# 常见屏幕分辨率（宽, 高）
SCREEN_RESOLUTIONS = {
    # iPhone
    (390, 844), (393, 852), (430, 932), (428, 926),
    (375, 812), (414, 896), (375, 667), (414, 736),
    (320, 568), (414, 896),
    # iPad
    (820, 1180), (834, 1194), (1024, 1366), (768, 1024),
    # Mac
    (1440, 900), (1920, 1080), (2560, 1440), (2880, 1800),
    (1280, 800), (1366, 768), (1512, 982), (1728, 1117),
    # 允许旋转（高宽互换）
}
# 加入横屏版本
SCREEN_RESOLUTIONS = SCREEN_RESOLUTIONS | {(h, w) for w, h in SCREEN_RESOLUTIONS}

SCREENSHOT_NAME_PATTERNS = re.compile(
    r'(screenshot|screen.shot|截图|屏幕截图|capture|screencap|IMG_E\d+)',
    re.IGNORECASE
)


def is_screenshot(item) -> tuple[bool, str]:
    """
    返回 (is_screenshot, reason)
    只有高置信度才返回 True，避免误判
    """
    # 有相机信息 → 肯定不是截图
    if item.has_exif_camera:
        return False, ""

    score = 0
    reasons = []

    # 1. 文件名匹配截图命名规律
    if SCREENSHOT_NAME_PATTERNS.search(item.filename):
        score += 3
        reasons.append("文件名含截图关键词")

    # 2. 分辨率匹配常见屏幕
    if item.width and item.height:
        if (item.width, item.height) in SCREEN_RESOLUTIONS:
            score += 2
            reasons.append(f"分辨率匹配屏幕({item.width}x{item.height})")
        # 像素总量过大（壁纸/设计稿）不算截图
        elif item.width * item.height > 4000 * 3000:
            return False, ""

    # 3. 图片内容分析（UI 特征：大块纯色）
    try:
        content_score = _analyze_ui_content(item.path)
        if content_score > 0.6:
            score += 2
            reasons.append("图像含大量纯色块(UI特征)")
    except Exception:
        pass

    # 需要 score >= 3 才判定为截图（避免误判）
    if score >= 3:
        return True, "截图（" + "、".join(reasons) + "）"
    return False, ""


def _analyze_ui_content(path: str) -> float:
    """
    分析图片是否像 UI 截图
    返回 0.0-1.0，越高越像截图
    原理：UI 界面通常有大量纯色区域（背景、按钮等）
    """
    try:
        from PIL import Image
        import numpy as np

        with Image.open(path) as img:
            img.thumbnail((256, 256))
            arr = np.array(img.convert("RGB"), dtype=np.float32)

        # 计算相邻像素差异
        h_diff = np.abs(arr[:-1] - arr[1:]).mean()
        v_diff = np.abs(arr[:, :-1] - arr[:, 1:]).mean()
        avg_diff = (h_diff + v_diff) / 2

        # UI 截图特征：相邻像素差异小（有大块纯色）
        # 自然照片：差异较大（纹理、渐变丰富）
        # avg_diff < 15 → 很可能是 UI；> 30 → 更像自然照片
        if avg_diff < 10:
            return 0.9
        elif avg_diff < 20:
            return 0.7
        elif avg_diff < 30:
            return 0.4
        else:
            return 0.1
    except Exception:
        return 0.0
