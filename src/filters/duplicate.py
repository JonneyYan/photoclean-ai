"""
Duplicate/similar photo detection.
Uses a bucket strategy (hash-prefix index) to reduce complexity from O(n²) to near O(n).
"""

import logging
import os
from collections import defaultdict

logger = logging.getLogger(__name__)


def build_hash_index(items: list, hash_size: int = 8,
                     cached_hashes: dict = None) -> tuple[dict, dict]:
    """
    Compute perceptual hashes for all photos.
    Returns (full_hash_table, newly_computed_hashes).
    cached_hashes: {uuid: phash_str} — already cached entries are skipped.
    """
    try:
        import imagehash
        from PIL import Image
    except ImportError:
        logger.warning("imagehash not installed, skipping duplicate detection. Run: pip install imagehash")
        return {}, {}

    cached_hashes = cached_hashes or {}
    hashes = {}
    new_hashes = {}  # Newly computed this run — must be written back to cache

    # Load cached hashes first
    for item in items:
        if item.is_video or item.uuid not in cached_hashes:
            continue
        try:
            hashes[item.uuid] = imagehash.hex_to_hash(cached_hashes[item.uuid])
        except Exception:
            pass

    # Compute hashes only for photos without a cached entry
    for item in items:
        if item.is_video or item.uuid in hashes:
            continue
        try:
            with Image.open(item.path) as img:
                img.thumbnail((512, 512))
                h = imagehash.phash(img, hash_size=hash_size)
                hashes[item.uuid] = h
                new_hashes[item.uuid] = str(h)
        except Exception as e:
            logger.debug(f"Hash computation failed {item.path}: {e}")

    return hashes, new_hashes


def find_duplicates(items: list, hash_size: int = 8, max_distance: int = 6,
                    cached_hashes: dict = None) -> tuple[dict, dict]:
    """
    Find duplicate/similar photos using a bucket strategy.

    Each hash is placed into multiple buckets by prefix.
    Only items in the same bucket are compared, so at least one bucket will
    co-locate any pair with hamming distance <= max_distance.
    Complexity: O(n * bucket_comparisons) vs O(n²) for brute force.

    Returns ({duplicate_uuid: original_uuid}, new_hashes).
    """
    hashes, new_hashes = build_hash_index(items, hash_size, cached_hashes)
    if not hashes:
        return {}, {}

    path_map = {item.uuid: item.path for item in items}

    num_buckets = 4
    bits_per_hash = hash_size * hash_size
    bucket_size = bits_per_hash // num_buckets

    buckets = [defaultdict(list) for _ in range(num_buckets)]
    hash_list = list(hashes.items())

    for uuid, h in hash_list:
        for b in range(num_buckets):
            shift = b * bucket_size
            bucket_key = (int(str(h), 16) >> shift) & ((1 << bucket_size) - 1)
            buckets[b][bucket_key].append(uuid)

    duplicate_pairs = set()
    processed_pairs = set()

    for bucket in buckets:
        for bucket_key, uuids_in_bucket in bucket.items():
            if len(uuids_in_bucket) < 2:
                continue
            for i in range(len(uuids_in_bucket)):
                for j in range(i + 1, len(uuids_in_bucket)):
                    uid_a = uuids_in_bucket[i]
                    uid_b = uuids_in_bucket[j]
                    pair = tuple(sorted([uid_a, uid_b]))
                    if pair in processed_pairs:
                        continue
                    processed_pairs.add(pair)
                    dist = hashes[uid_a] - hashes[uid_b]
                    if dist <= max_distance:
                        duplicate_pairs.add(pair)

    # Merge duplicate pairs into groups via Union-Find, keep the largest file per group
    parent = {}

    def find(x):
        if x not in parent:
            parent[x] = x
        if parent[x] != x:
            parent[x] = find(parent[x])
        return parent[x]

    def union(x, y):
        px, py = find(x), find(y)
        if px != py:
            parent[px] = py

    for uid_a, uid_b in duplicate_pairs:
        union(uid_a, uid_b)

    groups = defaultdict(list)
    for uid in hashes:
        groups[find(uid)].append(uid)

    duplicates = {}
    for group_uuids in groups.values():
        if len(group_uuids) < 2:
            continue
        try:
            best = max(group_uuids, key=lambda u: os.path.getsize(path_map[u]) if os.path.exists(path_map[u]) else 0)
        except Exception:
            best = group_uuids[0]
        for uid in group_uuids:
            if uid != best:
                duplicates[uid] = best

    cached_count = len(hashes) - len(new_hashes)
    logger.info(
        f"Found {len(duplicates)} duplicate/similar photos "
        f"({len(processed_pairs)} pairs compared, "
        f"{cached_count} from cache, {len(new_hashes)} newly computed)"
    )
    return duplicates, new_hashes


def find_duplicate_videos(items: list) -> dict[str, str]:
    """Detect duplicate videos by matching file size + duration."""
    key_map = defaultdict(list)
    for item in items:
        if not item.is_video:
            continue
        try:
            size = os.path.getsize(item.path)
            key = (size, round(item.duration, 1))
            key_map[key].append(item)
        except Exception:
            continue

    duplicates = {}
    for group in key_map.values():
        if len(group) > 1:
            for item in group[1:]:
                duplicates[item.uuid] = group[0].uuid

    logger.info(f"Found {len(duplicates)} duplicate videos")
    return duplicates
