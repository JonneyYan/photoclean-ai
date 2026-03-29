"""
Generate an HTML scan report showing all low-value items, their reason categories,
and AI scoring details.
"""

import base64
import html
import logging
import os
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# Limit thumbnail generation to keep HTML file size manageable
MAX_THUMBNAILS = 300
THUMB_SIZE = 180  # px


def _make_thumbnail_b64(path: str) -> str:
    """Resize an image and return it as a base64-encoded JPEG string. Returns '' on failure."""
    try:
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        from PIL import Image
        import io
        with Image.open(path) as img:
            img.thumbnail((THUMB_SIZE, THUMB_SIZE))
            img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=70)
            return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def _reason_category(reasons: list[str]) -> str:
    """Map a list of reason strings to a primary category key."""
    text = " ".join(reasons).lower()
    if "screenshot" in text or "截图" in text:    return "screenshots"
    if "duplicate" in text or "重复" in text:     return "duplicates"
    if "blurry" in text    or "模糊" in text:     return "blurry"
    if "exposure" in text  or "曝光" in text:     return "exposure"
    if "short video" in text or "短视频" in text: return "short_videos"
    if "ai" in text:                               return "ai_low"
    return "other"


_CATEGORY_LABEL = {
    "screenshots":  "Screenshots",
    "duplicates":   "Duplicates",
    "blurry":       "Blurry",
    "exposure":     "Exposure",
    "short_videos": "Short Videos",
    "ai_low":       "AI Low Score",
    "other":        "Other",
}

_CATEGORY_COLOR = {
    "screenshots":  "#6366f1",
    "duplicates":   "#f59e0b",
    "blurry":       "#8b5cf6",
    "exposure":     "#ef4444",
    "short_videos": "#14b8a6",
    "ai_low":       "#3b82f6",
    "other":        "#6b7280",
}

_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
       background: #f1f5f9; color: #1e293b; padding: 24px; }
h1 { font-size: 22px; font-weight: 700; margin-bottom: 4px; }
.subtitle { color: #64748b; font-size: 13px; margin-bottom: 24px; }

.stats { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 32px; }
.stat-card { background: #fff; border-radius: 12px; padding: 16px 24px;
             box-shadow: 0 1px 3px rgba(0,0,0,.08); min-width: 140px; }
.stat-card .num { font-size: 28px; font-weight: 700; }
.stat-card .label { font-size: 12px; color: #64748b; margin-top: 2px; }

.section { margin-bottom: 40px; }
.section-title { font-size: 16px; font-weight: 600; margin-bottom: 16px;
                 display: flex; align-items: center; gap: 8px; }
.badge { display: inline-block; padding: 2px 10px; border-radius: 99px;
         font-size: 12px; font-weight: 600; color: #fff; }

.grid { display: grid;
        grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
        gap: 16px; }
.card { background: #fff; border-radius: 12px; overflow: hidden;
        box-shadow: 0 1px 3px rgba(0,0,0,.08); }
.thumb { width: 100%; aspect-ratio: 1; object-fit: cover; background: #e2e8f0;
         display: flex; align-items: center; justify-content: center;
         font-size: 32px; color: #94a3b8; }
.thumb img { width: 100%; height: 100%; object-fit: cover; }
.card-body { padding: 10px 12px; }
.card-name { font-size: 11px; color: #64748b; white-space: nowrap;
             overflow: hidden; text-overflow: ellipsis; margin-bottom: 6px; }
.reason-tag { display: inline-block; padding: 2px 8px; border-radius: 6px;
              font-size: 11px; font-weight: 500; color: #fff; margin: 2px 2px 2px 0;
              word-break: break-all; white-space: normal; }
.ai-score { font-size: 12px; margin-top: 6px; color: #475569; }
.ai-reason { font-size: 11px; color: #64748b; margin-top: 4px; font-style: italic; }
.dim-row { display: flex; gap: 4px; margin-top: 6px; flex-wrap: wrap; }
.dim { font-size: 10px; padding: 1px 6px; border-radius: 4px; font-weight: 600; }
.dim-yes  { background: #dcfce7; color: #166534; }
.dim-no   { background: #fee2e2; color: #991b1b; }
.dim-maybe{ background: #fef9c3; color: #854d0e; }
.no-thumb { width: 100%; aspect-ratio: 1; background: #f1f5f9;
            display: flex; align-items: center; justify-content: center;
            font-size: 36px; }
"""


def _dim_pill(label: str, val: str) -> str:
    cls  = {"yes": "dim-yes", "no": "dim-no", "maybe": "dim-maybe"}.get(val, "dim-maybe")
    icon = {"yes": "✓",       "no": "✗",      "maybe": "?"}.get(val, "?")
    return f'<span class="dim {cls}">{label} {icon}</span>'


def _parse_ai_reason_dims(ai_reason: str) -> dict:
    """
    Infer per-dimension values from the ai_reason string
    (e.g. "AI: no people/pets, no clear subject") for display in the report.
    """
    if not ai_reason:
        return {}
    text = ai_reason.lower()
    label_map = {
        "PEOPLE":  "no people/pets",
        "SUBJECT": "no clear subject",
        "INTENT":  "looks accidental",
        "CONTENT": "mundane content",
    }
    dims = {}
    for dim, phrase in label_map.items():
        dims[dim] = "no" if phrase in text else "yes"
    return dims


def _card_html(item: dict, show_thumb: bool, thumb_b64: str) -> str:
    reasons  = item.get("reasons", [])
    category = _reason_category(reasons)
    color    = _CATEGORY_COLOR.get(category, "#6b7280")
    fname    = Path(item["file_path"]).name

    if show_thumb and thumb_b64:
        thumb_html = f'<div class="thumb"><img src="data:image/jpeg;base64,{thumb_b64}" loading="lazy"></div>'
    elif item.get("is_video"):
        thumb_html = '<div class="no-thumb">🎬</div>'
    else:
        thumb_html = '<div class="no-thumb">🖼</div>'

    reason_tags = "".join(
        f'<span class="reason-tag" style="background:{color}">{html.escape(r)}</span>'
        for r in reasons
    )

    ai_html   = ""
    ai_score  = item.get("ai_score")
    ai_reason = item.get("ai_reason") or ""
    if ai_score is not None:
        bar_color = "#ef4444" if ai_score < 0.3 else "#f59e0b" if ai_score < 0.6 else "#22c55e"
        ai_html += f'<div class="ai-score">AI score: <b style="color:{bar_color}">{ai_score:.2f}</b></div>'
        if ai_reason:
            ai_html += f'<div class="ai-reason">{html.escape(ai_reason)}</div>'
            dims = _parse_ai_reason_dims(ai_reason)
            if dims:
                dim_labels = {"PEOPLE": "People", "SUBJECT": "Subject", "INTENT": "Intent", "CONTENT": "Content"}
                pills = "".join(_dim_pill(dim_labels[d], v) for d, v in dims.items())
                ai_html += f'<div class="dim-row">{pills}</div>'

    return f"""
<div class="card">
  {thumb_html}
  <div class="card-body">
    <div class="card-name" title="{html.escape(fname)}">{html.escape(fname)}</div>
    <div>{reason_tags}</div>
    {ai_html}
  </div>
</div>"""


def generate_report(
    cache,
    low_value: dict,
    total_items: int,
    elapsed: float,
    report_path: str,
):
    """Write an HTML report to report_path."""
    print("  · Loading low-value entries...")
    db_results = {r["uuid"]: r for r in cache.get_low_value_results()}

    # Merge in-memory reasons (most current) with cache data (ai_score, ai_reason, etc.)
    items_data = []
    for uuid, reasons in low_value.items():
        entry = db_results.get(uuid, {})
        entry["uuid"] = uuid
        entry["reasons"] = reasons
        items_data.append(entry)

    groups: dict[str, list] = {}
    for item in items_data:
        cat = _reason_category(item.get("reasons", []))
        groups.setdefault(cat, []).append(item)

    print("  · Generating thumbnails...")
    thumb_cache: dict[str, str] = {}
    thumb_count = 0
    for item in items_data:
        if thumb_count >= MAX_THUMBNAILS:
            break
        path = item.get("file_path", "")
        if path and not item.get("is_video") and os.path.exists(path):
            thumb_cache[item["uuid"]] = _make_thumbnail_b64(path)
            thumb_count += 1

    sections_html = ""
    category_order = ["screenshots", "duplicates", "blurry", "exposure", "short_videos", "ai_low", "other"]
    for cat in category_order:
        group = groups.get(cat, [])
        if not group:
            continue
        color = _CATEGORY_COLOR.get(cat, "#6b7280")
        label = _CATEGORY_LABEL.get(cat, cat)
        cards = ""
        for item in group:
            uuid = item.get("uuid", "")
            b64  = thumb_cache.get(uuid, "")
            cards += _card_html(item, uuid in thumb_cache, b64)

        sections_html += f"""
<div class="section">
  <div class="section-title">
    <span class="badge" style="background:{color}">{label}</span>
    {len(group)} items
  </div>
  <div class="grid">{cards}</div>
</div>"""

    now        = datetime.now().strftime("%Y-%m-%d %H:%M")
    total_low  = len(low_value)
    ai_flagged = sum(1 for r in items_data if any("ai" in x.lower() for x in r.get("reasons", [])))

    html_out = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PhotoClean AI Scan Report</title>
<style>{_CSS}</style>
</head>
<body>
<h1>📸 PhotoClean AI Scan Report</h1>
<div class="subtitle">Generated: {now} &nbsp;|&nbsp; Duration: {elapsed:.0f}s</div>

<div class="stats">
  <div class="stat-card">
    <div class="num">{total_items}</div>
    <div class="label">Total items</div>
  </div>
  <div class="stat-card">
    <div class="num" style="color:#ef4444">{total_low}</div>
    <div class="label">Low-value</div>
  </div>
  <div class="stat-card">
    <div class="num" style="color:#3b82f6">{ai_flagged}</div>
    <div class="label">AI flagged</div>
  </div>
  <div class="stat-card">
    <div class="num" style="color:#22c55e">{total_items - total_low}</div>
    <div class="label">Kept</div>
  </div>
</div>

{sections_html}
</body>
</html>"""

    out_path = Path(report_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")
    logger.info(f"Report written to: {out_path}")
