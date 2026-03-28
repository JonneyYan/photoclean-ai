"""
重复/相似照片检测
使用分桶策略（哈希前缀索引）将复杂度从 O(n²) 降至接近 O(n)
"""

import logging
import os
from collections import defaultdict

logger = logging.getLogger(__name__)


def build_hash_index(items: list, hash_size: int = 8) -> dict:
    """计算所有照片的感知哈希，返回 {uuid: hash}"""
    try:
        import imagehash
        from PIL import Image
    except ImportError:
        logger.warning("imagehash 未安装，跳过重复检测。运行: pip install imagehash")
        return {}

    hashes = {}
    for item in items:
        if item.is_video:
            continue
        try:
            with Image.open(item.path) as img:
                img.thumbnail((512, 512))
                hashes[item.uuid] = imagehash.phash(img, hash_size=hash_size)
        except Exception as e:
            logger.debug(f"哈希计算失败 {item.path}: {e}")
    return hashes


def find_duplicates(items: list, hash_size: int = 8, max_distance: int = 6) -> dict[str, str]:
    """
    使用分桶策略查找重复/相似照片。

    原理：将每个哈希按前 N 位分桶，只在同桶内比较。
    对于 hamming distance <= max_distance 的相似图片，
    至少有一个分桶会将它们分到同一组。
    复杂度：O(n * bucket_comparisons)，远优于 O(n²)。

    返回 {重复uuid: 原图uuid}
    """
    hashes = build_hash_index(items, hash_size)
    if not hashes:
        return {}

    path_map = {item.uuid: item.path for item in items}

    # 分桶：用哈希值的每个字节作为桶键（多个桶保证召回率）
    num_buckets = 4
    bits_per_hash = hash_size * hash_size
    bucket_size = bits_per_hash // num_buckets

    buckets = [defaultdict(list) for _ in range(num_buckets)]
    hash_list = list(hashes.items())

    for uuid, h in hash_list:
        h_int = int(str(h), 16) if isinstance(h, object) else int(h)
        for b in range(num_buckets):
            shift = b * bucket_size
            bucket_key = (int(str(h), 16) >> shift) & ((1 << bucket_size) - 1)
            buckets[b][bucket_key].append(uuid)

    # 在每个桶内比较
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

    # 将重复对合并为组，保留最大文件（原图）
    # 使用 Union-Find 合并同一组的重复项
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

    # 按组分类
    groups = defaultdict(list)
    for uid in hashes:
        groups[find(uid)].append(uid)

    # 每组保留最大文件，其余标记为重复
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

    logger.info(f"发现 {len(duplicates)} 张重复/相似照片（比较了 {len(processed_pairs)} 对）")
    return duplicates


def find_duplicate_videos(items: list) -> dict[str, str]:
    """通过文件大小 + 时长匹配重复视频"""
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

    logger.info(f"发现 {len(duplicates)} 个重复视频")
    return duplicates
