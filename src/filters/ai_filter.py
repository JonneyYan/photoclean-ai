"""
AI content analysis via local Ollama (llava:7b).
Only called for photos that algorithm filters could not confidently classify.
Returns (score, reason) tuples.
"""

import base64
import logging
import re
import requests

logger = logging.getLogger(__name__)

# ── Scoring dimensions ────────────────────────────────────────
_DIMENSIONS = ["PEOPLE", "SUBJECT", "INTENT", "CONTENT"]
_WEIGHTS    = [0.35,    0.30,     0.20,    0.15]
# Model replies with 0 (no), 1 (yes), or 5 (unsure)
_VALUE_MAP  = {"0": 0.0, "1": 1.0, "5": 0.5}
_DIM_LABELS = {
    "PEOPLE":  "no people/pets",
    "SUBJECT": "no clear subject",
    "INTENT":  "looks accidental",
    "CONTENT": "mundane content",
}


def check_ollama(ollama_url: str, model: str) -> bool:
    """Return True if the Ollama service is reachable and the model is available."""
    try:
        resp = requests.get(f"{ollama_url}/api/tags", timeout=5)
        if resp.status_code == 200:
            models = [m["name"] for m in resp.json().get("models", [])]
            available = any(m.startswith(model.split(":")[0]) for m in models)
            if not available:
                logger.warning(f"Model {model} not found. Available: {models}")
            return available
        return False
    except Exception as e:
        logger.warning(f"Ollama unreachable ({ollama_url}): {e}")
        return False


def _parse_response(text: str) -> tuple[float, str]:
    """
    Parse the 4-dimension response:
        PEOPLE: 1
        SUBJECT: 0
        INTENT: 1
        CONTENT: 5
    Values: 0=no, 1=yes, 5=unsure.
    Falls back to SCORE:/plain-number format for backward compatibility.
    """
    values = {}
    for dim in _DIMENSIONS:
        m = re.search(rf"{dim}\s*[:\uff1a]\s*([015])", text, re.IGNORECASE)
        if m:
            values[dim] = _VALUE_MAP[m.group(1)]

    if len(values) >= 3:
        scores = [values.get(d, 0.5) for d in _DIMENSIONS]
        final = round(sum(s * w for s, w in zip(scores, _WEIGHTS)), 2)

        low_dims = [d for d in _DIMENSIONS if values.get(d) == 0.0]
        if low_dims:
            reason = "AI: " + ", ".join(_DIM_LABELS[d] for d in low_dims)
        elif final >= 0.5:
            reason = ""
        else:
            reason = "AI: low overall value"
        return final, reason

    # Fallback 1: SCORE: x.x
    m = re.search(r"SCORE\s*[:\uff1a]\s*(\d+\.?\d*)", text, re.IGNORECASE)
    if m:
        s = float(m.group(1))
        if s > 1.0:
            s /= 10.0
        return max(0.0, min(1.0, s)), ""

    # Fallback 2: plain number
    m = re.search(r"(\d+\.?\d*)", text)
    if m:
        s = float(m.group(1))
        if s > 1.0:
            s /= 10.0
        return max(0.0, min(1.0, s)), ""

    return 0.5, "AI: failed to parse response"


def score_image(image_path: str, ollama_url: str, model: str, prompt: str) -> tuple[float, str]:
    """
    Score a single image. Returns (score, reason).
    score: 0.0 (worthless) to 1.0 (high value).
    Returns (0.5, '') on failure (keep by default).
    """
    try:
        with open(image_path, "rb") as f:
            image_data = base64.b64encode(f.read()).decode()

        payload = {
            "model": model,
            "prompt": prompt,
            "images": [image_data],
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 120},
        }

        resp = requests.post(
            f"{ollama_url}/api/generate",
            json=payload,
            timeout=90,
        )
        resp.raise_for_status()
        text = resp.json().get("response", "").strip()
        logger.debug(f"AI raw response [{image_path}]: {text!r}")

        return _parse_response(text)
    except Exception as e:
        logger.debug(f"AI scoring failed {image_path}: {e}")
        return 0.5, ""


def score_video_frames(frame_paths: list[str], ollama_url: str, model: str, prompt: str) -> tuple[float, str]:
    """Score video keyframes, returning the result of the highest-scoring frame."""
    if not frame_paths:
        return 0.5, ""
    results = [score_image(fp, ollama_url, model, prompt) for fp in frame_paths]
    return max(results, key=lambda x: x[0])
