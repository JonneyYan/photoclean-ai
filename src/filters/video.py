"""视频过滤：短视频检测 + 关键帧提取（供 AI 分析）"""

import logging
import os
import tempfile

logger = logging.getLogger(__name__)


def is_short_video(duration: float, min_duration: float = 3.0) -> bool:
    """时长过短（误触录制）"""
    return 0 < duration < min_duration


def extract_keyframes(video_path: str, num_frames: int = 4) -> list[str]:
    """
    从视频中均匀提取关键帧，保存为临时 JPEG 文件
    返回临时文件路径列表（调用方负责删除）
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
        logger.debug(f"关键帧提取失败 {video_path}: {e}")
        return []


def get_video_duration(video_path: str) -> float:
    """获取视频时长（秒），失败返回 0"""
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
