"""
Screenshot detection using multiple signals to avoid false positives on real photos.

Detection logic (requires multiple conditions to be true):
1. No camera EXIF (necessary condition)
2. At least one of:
   - Filename matches screenshot naming patterns
   - Image contains large uniform-color blocks (UI characteristic)
"""

import logging
import re

logger = logging.getLogger(__name__)

# Common screen resolutions (portrait; landscape variants added below)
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
}
SCREEN_RESOLUTIONS = SCREEN_RESOLUTIONS | {(h, w) for w, h in SCREEN_RESOLUTIONS}

SCREENSHOT_NAME_PATTERNS = re.compile(
    r'(screenshot|screen.shot|screencap|capture|IMG_E\d+)',
    re.IGNORECASE
)


def is_screenshot(item) -> tuple[bool, str]:
    """
    Return (is_screenshot, reason).
    Only returns True with high confidence to minimise false positives.
    """
    # Native Photos metadata flag — most reliable signal
    if getattr(item, "is_native_screenshot", False):
        return True, "Screenshot (Photos metadata)"

    # Has camera info → definitely not a screenshot
    if item.has_exif_camera:
        return False, ""

    score = 0
    reasons = []

    # 1. Filename matches screenshot naming convention (strong signal, triggers alone)
    if SCREENSHOT_NAME_PATTERNS.search(item.filename):
        score += 4
        reasons.append("screenshot filename pattern")

    # 2. Image content analysis: large uniform-color blocks indicate UI
    try:
        content_score = _analyze_ui_content(item.path)
        if content_score > 0.85:
            score += 3
            reasons.append("UI-like content (uniform color blocks)")
    except Exception:
        pass

    if score >= 4:
        return True, "Screenshot (" + ", ".join(reasons) + ")"
    return False, ""


def _analyze_ui_content(path: str) -> float:
    """
    Estimate how likely an image is a UI screenshot (0.0–1.0).
    UI screenshots have large areas of uniform color; natural photos have richer variation.
    """
    try:
        from PIL import Image
        import numpy as np

        with Image.open(path) as img:
            img.thumbnail((256, 256))
            arr = np.array(img.convert("RGB"), dtype=np.float32)

        h_diff = np.abs(arr[:-1] - arr[1:]).mean()
        v_diff = np.abs(arr[:, :-1] - arr[:, 1:]).mean()
        avg_diff = (h_diff + v_diff) / 2

        # Low avg_diff → large uniform regions → likely UI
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
