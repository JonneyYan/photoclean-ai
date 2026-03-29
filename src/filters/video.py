"""Video filters: short-clip detection and keyframe extraction for AI analysis."""

import logging
import os
import tempfile

logger = logging.getLogger(__name__)


def is_short_video(duration: float, min_duration: float = 3.0) -> bool:
    """Return True if the clip is shorter than min_duration (accidental recording)."""
    return 0 < duration < min_duration


def extract_keyframes(video_path: str, num_frames: int = 4) -> list[str]:
    """
    Uniformly sample num_frames from the video and save them as temporary JPEG files.
    Returns a list of temp file paths. The caller is responsible for cleanup.
    """
    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            cap.release()
            return []

        frame_indices = [int(total * i / num_frames) for i in range(num_frames)]
        tmp_files = []
        tmp_dir = tempfile.mkdtemp()

        for idx in frame_indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ret, frame = cap.read()
            if not ret:
                continue
            out_path = os.path.join(tmp_dir, f"frame_{idx}.jpg")
            cv2.imwrite(out_path, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            tmp_files.append(out_path)

        cap.release()
        return tmp_files
    except Exception as e:
        logger.debug(f"Keyframe extraction failed {video_path}: {e}")
        return []


def get_video_duration(video_path: str) -> float:
    """Return video duration in seconds, or 0 on failure."""
    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS)
        total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()
        if fps > 0:
            return total / fps
        return 0.0
    except Exception:
        return 0.0
