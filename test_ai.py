"""
Quick test: score 3 photos from the Photos library using the current config.
Usage: .venv/bin/python test_ai.py
"""

import sys
import sqlite3
from pathlib import Path

sys.path.insert(0, "src")

from filters.ai_filter import _parse_response
import yaml
import requests
import base64


def get_sample_photos(n: int = 3) -> list[str]:
    """Pick n JPEG photo paths from the scan cache."""
    db = Path.home() / ".cache" / "photoclean-ai" / "scan_cache.db"
    if not db.exists():
        raise RuntimeError("Scan cache not found. Run the main scan first.")
    conn = sqlite3.connect(str(db))
    rows = conn.execute(
        "SELECT file_path FROM scan_results WHERE is_video=0 AND file_path LIKE '%.jpeg' LIMIT ?", (n,)
    ).fetchall()
    conn.close()
    return [r[0] for r in rows]


def main():
    with open("config.yaml") as f:
        cfg = yaml.safe_load(f)

    prompt = cfg["ai"]["prompt"]
    url = cfg["ai"]["ollama_url"]
    model = cfg["ai"]["model"]

    photos = get_sample_photos(3)
    if not photos:
        print("No photos found in cache.")
        return

    for i, path in enumerate(photos, 1):
        print(f"\n--- Photo {i}: {Path(path).name} ---")
        with open(path, "rb") as f:
            img_b64 = base64.b64encode(f.read()).decode()
        payload = {
            "model": model,
            "prompt": prompt,
            "images": [img_b64],
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 120},
        }
        resp = requests.post(f"{url}/api/generate", json=payload, timeout=90)
        raw = resp.json().get("response", "").strip()
        print("Raw response:")
        print(raw)
        score, reason = _parse_response(raw)
        print(f"Parsed: score={score}, reason={reason!r}")


if __name__ == "__main__":
    main()
