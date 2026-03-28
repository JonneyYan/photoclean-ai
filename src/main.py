"""
photoclean-ai 主程序
两阶段过滤：算法过滤 → AI 评分 → 创建"待删除"相册
支持增量扫描，第二次运行只处理新增内容
"""

import logging
import os
import shutil
import sys
import time
from pathlib import Path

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
║   AI 驱动的照片/视频低价值内容清理工具   ║
╚══════════════════════════════════════════╝
""")


def run(config: dict):
    logger = logging.getLogger(__name__)
    start_time = time.time()

    # ── 1. 定位图库 ──────────────────────────────────────────
    library_path = find_photos_library(config.get("photos_library", ""))
    if not library_path:
        sys.exit(1)
    print(f"📚 图库路径: {library_path}")

    # ── 2. 扫描媒体文件 ──────────────────────────────────────
    print("🔍 扫描媒体文件...")
    items = scan_library(library_path)
    photos = [i for i in items if not i.is_video]
    videos = [i for i in items if i.is_video]
    print(f"   照片: {len(photos)} 张  视频: {len(videos)} 个")

    # ── 3. 初始化缓存 ─────────────────────────────────────────
    cache = ScanCache()
    cache_stats = cache.stats()
    cached_count = cache_stats["total"]
    new_items = [i for i in items if not cache.is_cached(i.uuid, i.path)]
    cached_items = [i for i in items if cache.is_cached(i.uuid, i.path)]

    if cached_count > 0:
        print(f"💾 缓存命中: {len(cached_items)} 项（跳过），新增: {len(new_items)} 项")
    else:
        print(f"💾 首次扫描，无缓存")

    # ── 4. 检查 Ollama ───────────────────────────────────────
    ai_cfg = config.get("ai", {})
    ai_enabled = ai_cfg.get("enabled", True)
    ollama_url = ai_cfg.get("ollama_url", "http://localhost:11434")
    model = ai_cfg.get("model", "llava:7b")

    if ai_enabled:
        if check_ollama(ollama_url, model):
            print(f"🤖 Ollama 已就绪，模型: {model}")
        else:
            print("⚠️  Ollama 不可用，将跳过 AI 分析（仅算法过滤）")
            ai_enabled = False

    # ── 5. 算法过滤（仅处理新增文件）────────────────────────
    print(f"\n📊 第一阶段：算法过滤（{len(new_items)} 个新文件）")

    blur_cfg = config.get("blur", {})
    exp_cfg = config.get("exposure", {})
    dup_cfg = config.get("duplicate", {})
    vid_cfg = config.get("video", {})

    low_value = {}   # uuid -> [reason]
    borderline = []  # 需要 AI 进一步判断

    new_photos = [i for i in new_items if not i.is_video]
    new_videos = [i for i in new_items if i.is_video]

    # 5a. 照片过滤
    for item in tqdm(new_photos, desc="  分析照片", unit="张", leave=False):
        reasons = []
        blur_score = None
        exposure_str = None

        # 截图检测
        flagged, reason = is_screenshot(item)
        if flagged:
            reasons.append(reason)

        # 模糊检测
        if blur_cfg.get("enabled", True) and not reasons:
            blurry, variance = detect_blur(item.path, blur_cfg.get("threshold", 80))
            blur_score = variance
            if blurry:
                reasons.append(f"模糊（方差={variance}）")

        # 曝光检测
        if exp_cfg.get("enabled", True) and not reasons:
            abnormal, reason, mean = detect_exposure(
                item.path,
                exp_cfg.get("dark_threshold", 30),
                exp_cfg.get("bright_threshold", 230),
            )
            exposure_str = f"{reason}:{mean}"
            if abnormal:
                reasons.append(f"曝光异常（{reason}，均值={mean}）")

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

    # 5b. 视频过滤
    for item in tqdm(new_videos, desc="  分析视频", unit="个", leave=False):
        reasons = []
        duration = item.duration if item.duration > 0 else get_video_duration(item.path)

        if vid_cfg.get("enabled", True) and is_short_video(duration, vid_cfg.get("min_duration", 3.0)):
            reasons.append(f"短视频（时长 {duration:.1f}s）")

        is_low = bool(reasons)
        cache.save_result(
            uuid=item.uuid, path=item.path, is_video=True,
            is_low_value=is_low, reasons=reasons
        )

        if is_low:
            low_value[item.uuid] = reasons
        elif ai_enabled:
            borderline.append(item)

    # 5c. 从缓存加载已有结果
    for item in cached_items:
        result = cache.get_result(item.uuid)
        if result and result["is_low_value"]:
            low_value[item.uuid] = result["reasons"]

    # 5d. 重复检测（全量，因为新照片可能与旧照片重复）
    if dup_cfg.get("enabled", True):
        print("  · 检测重复照片...")
        dup_map = find_duplicates(
            items,
            hash_size=dup_cfg.get("hash_size", 8),
            max_distance=dup_cfg.get("max_distance", 6),
        )
        for uid, orig in dup_map.items():
            if uid not in low_value:
                low_value[uid] = [f"重复照片（原图: {orig[:8]}...）"]

        dup_vid = find_duplicate_videos(items)
        for uid, orig in dup_vid.items():
            if uid not in low_value:
                low_value[uid] = [f"重复视频（原视频: {orig[:8]}...）"]

    print(f"\n  算法过滤：{len(low_value)} 个低价值 | 待 AI 分析：{len(borderline)} 个")

    # ── 6. AI 分析 ────────────────────────────────────────────
    if ai_enabled and borderline:
        print(f"\n🤖 第二阶段：AI 分析（{len(borderline)} 个）")
        ai_prompt = ai_cfg.get("prompt", "Rate this image 0.0-1.0. Reply with number only.")
        score_threshold = ai_cfg.get("score_threshold", 0.3)
        tmp_dirs = []

        for item in tqdm(borderline, desc="  AI 评分", unit="个"):
            try:
                if item.is_video:
                    frames = extract_keyframes(item.path)
                    if frames:
                        tmp_dirs.append(os.path.dirname(frames[0]))
                    ai_score = score_video_frames(frames, ollama_url, model, ai_prompt)
                else:
                    ai_score = score_image(item.path, ollama_url, model, ai_prompt)

                item.score = ai_score
                is_low = ai_score < score_threshold
                reasons = [f"AI 评分低（{ai_score:.2f}）"] if is_low else []

                # 更新缓存加入 AI 分数
                cache.save_result(
                    uuid=item.uuid, path=item.path, is_video=item.is_video,
                    ai_score=ai_score, is_low_value=is_low, reasons=reasons
                )

                if is_low:
                    low_value[item.uuid] = reasons
            except Exception as e:
                logger.debug(f"AI 分析异常 {item.uuid}: {e}")

        for d in set(tmp_dirs):
            shutil.rmtree(d, ignore_errors=True)

    # ── 7. 创建 Photos 相册 ───────────────────────────────────
    total_low = len(low_value)
    elapsed = time.time() - start_time

    if total_low == 0:
        print(f"\n✅ 未发现低价值内容，图库状态良好！（耗时 {elapsed:.0f}s）")
        return

    album_name = config.get("album_name", "待删除 - PhotoClean AI")
    print(f"\n📂 创建相册 [{album_name}]，共 {total_low} 项...")

    if not create_album(album_name):
        print("❌ 创建相册失败，请确认 Photos.app 已开启且已授权终端访问照片")
        sys.exit(1)

    uuids = list(low_value.keys())
    added = add_to_album(uuids, album_name)

    # ── 8. 统计摘要 ──────────────────────────────────────────
    reason_counts = {}
    for reasons in low_value.values():
        for r in reasons:
            key = r.split("（")[0]
            reason_counts[key] = reason_counts.get(key, 0) + 1

    print(f"""
╔══════════════════════════════════════╗
║            扫描完成 ✅               ║
╠══════════════════════════════════════╣
║  总媒体数：{len(items):<6} 项              ║
║  低价值：  {total_low:<6} 项              ║
║  已加入相册：{added:<4} 项              ║
║  耗时：    {elapsed:<6.0f}s              ║
╠══════════════════════════════════════╣""")
    for reason, count in sorted(reason_counts.items(), key=lambda x: -x[1]):
        print(f"║  · {reason:<18} {count:>4} 项     ║")
    print(f"""╠══════════════════════════════════════╣
║  打开 Photos.app，在相册            ║
║  「{album_name}」 ║
║  中确认后手动删除                    ║
╚══════════════════════════════════════╝""")

    open_album(album_name)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="photoclean-ai — AI 驱动的照片清理工具")
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    parser.add_argument("--clear-cache", action="store_true", help="清空扫描缓存，强制全量重新扫描")
    args = parser.parse_args()

    print_banner()
    cfg = load_config(args.config)
    setup_logging(cfg.get("log_level", "INFO"))

    if args.clear_cache:
        ScanCache().clear()
        print("🗑️  缓存已清空，将执行全量扫描\n")

    run(cfg)
