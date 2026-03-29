"""
photoclean-ai main program.
Two-stage filtering: algorithm filters → AI scoring → Photos album creation.
Supports incremental scanning; only new/modified files are processed on subsequent runs.
"""

import gc
import logging
import os
import resource
import shutil
import sys
import time
from pathlib import Path

# Raise the file descriptor limit before importing anything else.
# The default (256) is insufficient when scanning large Photos libraries.
try:
    _soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(8192, _hard), _hard))
except Exception:
    pass

import yaml
from tqdm import tqdm

from scanner import find_photos_library, scan_library, MediaItem
from cache import ScanCache
from filters.blur import detect_blur
from filters.duplicate import find_duplicates, find_duplicate_videos
from filters.exposure import detect_exposure
from filters.screenshot import is_screenshot
from filters.video import is_short_video, extract_keyframes, get_video_duration
from filters.ai_filter import check_ollama, score_image, score_video_frames
from album import create_album, add_to_album, open_album


# ── Reason category mapping ───────────────────────────────────
_CATEGORY_SUFFIX = {
    "screenshots":   "-Screenshots",
    "duplicates":    "-Duplicates",
    "blurry":        "-Blurry",
    "exposure":      "-Exposure",
    "short_videos":  "-Short Videos",
    "ai_low":        "-AI Low Score",
    "other":         "-Other",
}


def _reason_category(reasons: list[str]) -> str:
    text = " ".join(reasons).lower()
    # Support both English (new) and Chinese (legacy cache) reason strings
    if "screenshot" in text or "截图" in text:    return "screenshots"
    if "duplicate" in text or "重复" in text:     return "duplicates"
    if "blurry" in text    or "模糊" in text:     return "blurry"
    if "exposure" in text  or "曝光" in text:     return "exposure"
    if "short video" in text or "短视频" in text: return "short_videos"
    if "ai" in text:                               return "ai_low"
    return "other"


def _add_to_category_albums(uuid_reasons: dict, base_name: str) -> dict[str, int]:
    """Group items by reason category, create one album per category, and add items."""
    groups: dict[str, list[str]] = {}
    for uuid, reasons in uuid_reasons.items():
        cat = _reason_category(reasons)
        groups.setdefault(cat, []).append(uuid)

    results = {}
    for cat, uuids in groups.items():
        album = base_name + _CATEGORY_SUFFIX[cat]
        if create_album(album):
            added = add_to_album(uuids, album)
            results[cat] = added
        else:
            logger.warning(f"Failed to create album: {album}")
            results[cat] = 0
    return results


def setup_logging(level: str):
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def load_config(config_path: str = "config.yaml") -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def print_banner():
    print("""
╔══════════════════════════════════════════╗
║         photoclean-ai  v1.0              ║
║   AI-powered photo & video cleaner       ║
╚══════════════════════════════════════════╝
""")


def run(config: dict):
    logger = logging.getLogger(__name__)
    start_time = time.time()

    # ── 1. Locate library ────────────────────────────────────
    library_path = find_photos_library(config.get("photos_library", ""))
    if not library_path:
        sys.exit(1)
    print(f"📚 Library: {library_path}")

    # ── 2. Scan media files ──────────────────────────────────
    print("🔍 Scanning media files...")
    items = scan_library(library_path)
    gc.collect()
    photos = [i for i in items if not i.is_video]
    videos = [i for i in items if i.is_video]
    print(f"   Photos: {len(photos)}   Videos: {len(videos)}")

    # ── 3. Initialise cache ──────────────────────────────────
    cache = ScanCache()
    cache_stats = cache.stats()
    cached_count = cache_stats["total"]
    # Batch-load cache signatures to avoid opening a SQLite connection per file
    cached_sigs = cache.load_signatures()
    new_items, cached_items = [], []
    for item in items:
        try:
            st = os.stat(item.path)
            sig = cached_sigs.get(item.uuid)
            if sig and abs(sig[0] - st.st_mtime) < 1.0 and sig[1] == st.st_size:
                cached_items.append(item)
            else:
                new_items.append(item)
        except OSError:
            new_items.append(item)

    if cached_count > 0:
        print(f"💾 Cache hits: {len(cached_items)} (skipped)   New: {len(new_items)}")
    else:
        print("💾 First run, no cache")

    # ── 4. Check Ollama ──────────────────────────────────────
    ai_cfg = config.get("ai", {})
    ai_enabled = ai_cfg.get("enabled", True)
    ollama_url = ai_cfg.get("ollama_url", "http://localhost:11434")
    model = ai_cfg.get("model", "llava:7b")

    if ai_enabled:
        if check_ollama(ollama_url, model):
            print(f"🤖 Ollama ready, model: {model}")
        else:
            print("⚠️  Ollama unavailable, skipping AI analysis (algorithm filters only)")
            ai_enabled = False

    # ── 5. Algorithm filters (new files only) ────────────────
    print(f"\n📊 Stage 1: Algorithm filters ({len(new_items)} new files)")

    blur_cfg = config.get("blur", {})
    exp_cfg  = config.get("exposure", {})
    dup_cfg  = config.get("duplicate", {})
    vid_cfg  = config.get("video", {})

    low_value  = {}   # uuid -> [reason, ...]
    borderline = []   # items queued for AI analysis

    new_photos = [i for i in new_items if not i.is_video]
    new_videos  = [i for i in new_items if i.is_video]

    # 5a. Photo filters
    for item in tqdm(new_photos, desc="  Photos", unit="img", leave=False):
        reasons = []
        blur_score   = None
        exposure_str = None

        flagged, reason = is_screenshot(item)
        if flagged:
            reasons.append(reason)

        if blur_cfg.get("enabled", True) and not reasons:
            blurry, variance = detect_blur(item.path, blur_cfg.get("threshold", 80))
            blur_score = variance
            if blurry:
                reasons.append(f"Blurry (variance={variance})")

        if exp_cfg.get("enabled", True) and not reasons:
            abnormal, reason, mean = detect_exposure(
                item.path,
                exp_cfg.get("dark_threshold", 30),
                exp_cfg.get("bright_threshold", 230),
            )
            exposure_str = f"{reason}:{mean}"
            if abnormal:
                reasons.append(f"Exposure anomaly ({reason}, mean={mean})")

        is_low = bool(reasons)
        cache.save_result(
            uuid=item.uuid, path=item.path, is_video=False,
            blur_score=blur_score, exposure=exposure_str,
            is_low_value=is_low, reasons=reasons
        )

        if is_low:
            low_value[item.uuid] = reasons
        elif ai_enabled:
            borderline.append(item)

    # 5b. Video filters
    for item in tqdm(new_videos, desc="  Videos", unit="vid", leave=False):
        reasons = []
        duration = item.duration if item.duration > 0 else get_video_duration(item.path)

        if vid_cfg.get("enabled", True) and is_short_video(duration, vid_cfg.get("min_duration", 3.0)):
            reasons.append(f"Short video ({duration:.1f}s)")

        is_low = bool(reasons)
        cache.save_result(
            uuid=item.uuid, path=item.path, is_video=True,
            is_low_value=is_low, reasons=reasons
        )

        if is_low:
            low_value[item.uuid] = reasons
        elif ai_enabled:
            borderline.append(item)

    # 5c. Re-evaluate cached items with current thresholds
    #     (allows threshold changes without clearing the cache)
    for item in cached_items:
        result = cache.get_result(item.uuid)
        if not result:
            continue

        reasons = []

        if not item.is_video:
            flagged, reason = is_screenshot(item)
            if flagged:
                reasons.append(reason)

            if not reasons and blur_cfg.get("enabled", True):
                blur_score = result.get("blur_score")
                if blur_score is not None and blur_score >= 0:
                    if blur_score < blur_cfg.get("threshold", 50):
                        reasons.append(f"Blurry (variance={blur_score})")

            if not reasons and exp_cfg.get("enabled", True):
                exposure = result.get("exposure") or ""
                if ":" in exposure:
                    exp_type, mean_str = exposure.split(":", 1)
                    try:
                        mean = float(mean_str)
                        if mean >= 0:  # mean < 0 means detection failed (e.g. unreadable HEIC)
                            if mean < exp_cfg.get("dark_threshold", 20):
                                reasons.append(f"Exposure anomaly (dark, mean={mean})")
                            elif mean > exp_cfg.get("bright_threshold", 245):
                                reasons.append(f"Exposure anomaly (bright, mean={mean})")
                    except ValueError:
                        pass

            if not reasons and ai_cfg.get("enabled", True):
                ai_score = result.get("ai_score")
                if ai_score is not None and ai_score < ai_cfg.get("score_threshold", 0.3):
                    ai_reason = result.get("ai_reason") or ""
                    reason_text = f"AI low score ({ai_score:.2f})"
                    if ai_reason:
                        reason_text += f": {ai_reason}"
                    reasons.append(reason_text)

        else:
            duration = item.duration if item.duration > 0 else 0
            if not duration and result.get("reasons"):
                for r in result["reasons"]:
                    # Support both English and legacy Chinese reason format
                    if "short video" in r.lower() or "短视频" in r:
                        try:
                            duration = float(r.split("(")[1].rstrip("s)").strip() if "(" in r
                                             else r.split("时长")[1].split("s")[0].strip())
                        except Exception:
                            pass
            if vid_cfg.get("enabled", True) and is_short_video(duration, vid_cfg.get("min_duration", 3.0)):
                reasons.append(f"Short video ({duration:.1f}s)")

            if not reasons and ai_cfg.get("enabled", True):
                ai_score = result.get("ai_score")
                if ai_score is not None and ai_score < ai_cfg.get("score_threshold", 0.3):
                    reasons.append(f"AI low score ({ai_score:.2f})")

        if reasons:
            low_value[item.uuid] = reasons
        elif ai_enabled and result.get("ai_score") is None:
            borderline.append(item)

    # 5d. Duplicate detection (full scan, since new photos may duplicate old ones)
    if dup_cfg.get("enabled", True):
        print("  · Detecting duplicates...")
        cached_phashes = cache.get_all_phashes()
        dup_map, new_phashes = find_duplicates(
            items,
            hash_size=dup_cfg.get("hash_size", 8),
            max_distance=dup_cfg.get("max_distance", 6),
            cached_hashes=cached_phashes,
        )
        for uuid, phash_str in new_phashes.items():
            cache.save_phash(uuid, phash_str)
        for uid, orig in dup_map.items():
            if uid not in low_value:
                low_value[uid] = [f"Duplicate photo (original: {orig[:8]}...)"]

        dup_vid = find_duplicate_videos(items)
        for uid, orig in dup_vid.items():
            if uid not in low_value:
                low_value[uid] = [f"Duplicate video (original: {orig[:8]}...)"]

    print(f"\n  Algorithm filters: {len(low_value)} low-value | AI queue: {len(borderline)}")

    # ── 6. AI analysis ───────────────────────────────────────
    if ai_enabled and borderline:
        print(f"\n🤖 Stage 2: AI analysis ({len(borderline)} items)")
        ai_prompt = ai_cfg.get("prompt", "Rate this image 0.0-1.0. Reply with number only.")
        score_threshold = ai_cfg.get("score_threshold", 0.3)
        tmp_dirs = []

        try:
            for item in tqdm(borderline, desc="  AI scoring", unit="item"):
                try:
                    if item.is_video:
                        frames = extract_keyframes(item.path)
                        if frames:
                            tmp_dirs.append(os.path.dirname(frames[0]))
                        ai_score, ai_reason = score_video_frames(frames, ollama_url, model, ai_prompt)
                    else:
                        ai_score, ai_reason = score_image(item.path, ollama_url, model, ai_prompt)

                    is_low = ai_score < score_threshold
                    reason_text = f"AI low score ({ai_score:.2f})"
                    if is_low and ai_reason:
                        reason_text += f": {ai_reason}"
                    reasons = [reason_text] if is_low else []

                    cache.save_result(
                        uuid=item.uuid, path=item.path, is_video=item.is_video,
                        ai_score=ai_score, ai_reason=ai_reason,
                        is_low_value=is_low, reasons=reasons
                    )

                    if is_low:
                        low_value[item.uuid] = reasons
                except Exception as e:
                    logger.debug(f"AI analysis error {item.uuid}: {e}")
        except KeyboardInterrupt:
            print("\n⚠️  AI analysis interrupted. Progress saved to cache; resume by re-running.")

        for d in set(tmp_dirs):
            shutil.rmtree(d, ignore_errors=True)

    # ── 7. Create Photos albums ──────────────────────────────
    total_low = len(low_value)
    elapsed = time.time() - start_time

    if total_low == 0:
        print(f"\n✅ No low-value content found. Library looks good! ({elapsed:.0f}s)")
        return

    album_name = config.get("album_name", "To Delete - PhotoClean AI")
    print(f"\n📂 Creating category albums ({total_low} items)...")

    cat_results = _add_to_category_albums(low_value, album_name)
    added = sum(cat_results.values())

    # ── 8. Summary ───────────────────────────────────────────
    print(f"""
╔══════════════════════════════════════╗
║           Scan complete ✅           ║
╠══════════════════════════════════════╣
║  Total:      {len(items):<6} items            ║
║  Low-value:  {total_low:<6} items            ║
║  Added:      {added:<6} items            ║
║  Time:       {elapsed:<6.0f}s               ║
╠══════════════════════════════════════╣""")
    for cat, count in sorted(cat_results.items(), key=lambda x: -x[1]):
        album = album_name + _CATEGORY_SUFFIX[cat]
        print(f"║  · {album:<26} {count:>3}  ║")
    print("""╠══════════════════════════════════════╣
║  Open Photos.app to review and      ║
║  delete the flagged items.          ║
╚══════════════════════════════════════╝""")

    first_cat = next((c for c, n in cat_results.items() if n > 0), None)
    if first_cat:
        open_album(album_name + _CATEGORY_SUFFIX[first_cat])

    # ── 9. Generate HTML report ──────────────────────────────
    report_path = config.get("report_path", "./report.html")
    if report_path:
        try:
            from report import generate_report
            generate_report(
                cache=cache,
                low_value=low_value,
                total_items=len(items),
                elapsed=elapsed,
                report_path=report_path,
            )
            print(f"\n📄 Report saved: {report_path}")
        except Exception as e:
            logger.warning(f"Report generation failed: {e}")


def reclassify_from_cache(cfg: dict):
    """Read low-value entries from cache and add them to category albums without re-scanning."""
    cache = ScanCache()
    results = cache.get_low_value_results()
    if not results:
        print("No low-value entries in cache.")
        return

    uuid_reasons = {r["uuid"]: r["reasons"] for r in results}
    album_name = cfg.get("album_name", "To Delete - PhotoClean AI")
    print(f"📂 Reclassifying {len(uuid_reasons)} items from cache...")

    cat_results = _add_to_category_albums(uuid_reasons, album_name)
    added = sum(cat_results.values())

    print(f"\n✅ Done. Added {added} items:")
    for cat, count in sorted(cat_results.items(), key=lambda x: -x[1]):
        print(f"   · {album_name + _CATEGORY_SUFFIX[cat]:<35} {count}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="photoclean-ai — AI-powered photo & video cleaner for macOS")
    parser.add_argument("--config", default="config.yaml", help="Path to config file")
    parser.add_argument("--clear-cache", action="store_true", help="Clear scan cache and force a full re-scan")
    parser.add_argument("--reclassify", action="store_true", help="Re-create category albums from cache (no re-scan)")
    args = parser.parse_args()

    print_banner()
    cfg = load_config(args.config)
    setup_logging(cfg.get("log_level", "INFO"))

    if args.reclassify:
        reclassify_from_cache(cfg)
        sys.exit(0)

    if args.clear_cache:
        ScanCache().clear()
        print("🗑️  Cache cleared, full scan will run\n")

    run(cfg)
