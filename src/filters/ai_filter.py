"""
AI 内容分析：调用本地 Ollama (llava:7b) 对照片/视频帧评分
只对算法无法确定的边界内容调用，减少处理时间
"""

import base64
import logging
import re
import shutil
import requests

logger = logging.getLogger(__name__)


def check_ollama(ollama_url: str, model: str) -> bool:
    """检查 Ollama 服务是否可用"""
    try:
        resp = requests.get(f"{ollama_url}/api/tags", timeout=5)
        if resp.status_code == 200:
            models = [m["name"] for m in resp.json().get("models", [])]
            available = any(m.startswith(model.split(":")[0]) for m in models)
            if not available:
                logger.warning(f"模型 {model} 未找到，已有模型: {models}")
            return available
        return False
    except Exception as e:
        logger.warning(f"Ollama 服务不可达 ({ollama_url}): {e}")
        return False


def score_image(image_path: str, ollama_url: str, model: str, prompt: str) -> float:
    """
    对单张图片评分，返回 0.0-1.0
    0.0 = 完全无价值，1.0 = 高价值
    失败时返回 0.5（不确定，保留）
    """
    try:
        with open(image_path, "rb") as f:
            image_data = base64.b64encode(f.read()).decode()

        payload = {
            "model": model,
            "prompt": prompt,
            "images": [image_data],
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 10},
        }

        resp = requests.post(
            f"{ollama_url}/api/generate",
            json=payload,
            timeout=60,
        )
        resp.raise_for_status()
        text = resp.json().get("response", "0.5").strip()

        # 提取数字
        match = re.search(r"(\d+\.?\d*)", text)
        if match:
            score = float(match.group(1))
            # 兼容 0-10 评分
            if score > 1.0:
                score = score / 10.0
            return max(0.0, min(1.0, score))
        return 0.5
    except Exception as e:
        logger.debug(f"AI 评分失败 {image_path}: {e}")
        return 0.5


def score_video_frames(frame_paths: list[str], ollama_url: str, model: str, prompt: str) -> float:
    """对视频关键帧评分，取最高分（有一帧有价值就保留）"""
    if not frame_paths:
        return 0.5
    scores = [score_image(fp, ollama_url, model, prompt) for fp in frame_paths]
    return max(scores)
