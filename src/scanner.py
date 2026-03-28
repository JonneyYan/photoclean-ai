"""
扫描 Photos 图库，返回所有照片和视频的元数据。
优先使用 osxphotos，失败时回退到直接读取 SQLite 数据库。
"""

import os
import sqlite3
import subprocess
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class MediaItem:
    uuid: str
    path: str
    filename: str
    is_video: bool
    width: int = 0
    height: int = 0
    duration: float = 0.0  # 视频时长（秒）
    has_exif_camera: bool = True  # False 表示可能是截图
    score: float = 1.0  # 最终评分（0=低价值，1=高价值）
    reasons: list = field(default_factory=list)  # 被标记的原因


def find_photos_library(custom_path: str = "") -> Optional[Path]:
    if custom_path:
        p = Path(custom_path).expanduser()
        if p.exists():
            return p
        logger.error(f"指定的图库路径不存在: {custom_path}")
        return None

    default = Path.home() / "Pictures" / "照片图库.photoslibrary"
    if default.exists():
        return default

    # 查找其他可能的位置
    for candidate in Path.home().glob("Pictures/*.photoslibrary"):
        return candidate

    logger.error("未找到 Photos 图库，请在 config.yaml 中指定 photos_library 路径")
    return None


def scan_with_osxphotos(library_path: Path) -> Optional[list[MediaItem]]:
    """尝试使用 osxphotos 扫描"""
    try:
        import osxphotos
        db = osxphotos.PhotosDB(dbfile=str(library_path))
        photos = db.photos()
        items = []
        for p in photos:
            if p.path is None:
                continue
            item = MediaItem(
                uuid=p.uuid,
                path=p.path,
                filename=p.filename,
                is_video=p.ismovie,
                width=p.width or 0,
                height=p.height or 0,
                duration=p.duration or 0.0,
                has_exif_camera=bool(p.camera_make or p.camera_model),
            )
            items.append(item)
        logger.info(f"osxphotos 扫描完成，共 {len(items)} 个媒体文件")
        return items
    except Exception as e:
        logger.warning(f"osxphotos 扫描失败: {e}，切换到 SQLite 模式")
        return None


def scan_with_sqlite(library_path: Path) -> list[MediaItem]:
    """直接读取 Photos SQLite 数据库（兼容 macOS 26.x）"""
    db_path = library_path / "database" / "Photos.sqlite"
    if not db_path.exists():
        # 旧版路径
        db_path = library_path / "Database" / "Photos.sqlite"

    if not db_path.exists():
        raise FileNotFoundError(f"找不到 Photos 数据库: {db_path}")

    # Photos 数据库可能被锁定，复制一份再读取
    import shutil, tempfile
    tmp_dir = tempfile.mkdtemp()
    tmp_db = os.path.join(tmp_dir, "Photos.sqlite")
    shutil.copy2(str(db_path), tmp_db)

    # 同时复制 WAL 文件（如果存在）
    for ext in ["-wal", "-shm"]:
        src = str(db_path) + ext
        if os.path.exists(src):
            shutil.copy2(src, tmp_db + ext)

    items = []
    try:
        conn = sqlite3.connect(tmp_db)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        # 查询所有媒体资产
        cur.execute("""
            SELECT
                ZASSET.ZUUID,
                ZASSET.ZDIRECTORY,
                ZASSET.ZFILENAME,
                ZASSET.ZKIND,
                ZASSET.ZWIDTH,
                ZASSET.ZHEIGHT,
                ZASSET.ZDURATION,
                ZADDITIONALASSETATTRIBUTES.ZCAMERAMAKE
            FROM ZASSET
            LEFT JOIN ZADDITIONALASSETATTRIBUTES
                ON ZASSET.Z_PK = ZADDITIONALASSETATTRIBUTES.ZASSET
            WHERE ZASSET.ZTRASHEDSTATE = 0
              AND ZASSET.ZHIDDEN = 0
        """)

        # 确定原始文件根目录
        originals_root = library_path / "originals"
        if not originals_root.exists():
            originals_root = library_path / "Masters"

        for row in cur.fetchall():
            uuid = row["ZUUID"] or ""
            directory = row["ZDIRECTORY"] or ""
            filename = row["ZFILENAME"] or ""
            kind = row["ZKIND"] or 0  # 0=照片, 1=视频
            width = row["ZWIDTH"] or 0
            height = row["ZHEIGHT"] or 0
            duration = row["ZDURATION"] or 0.0
            camera_make = row["ZCAMERAMAKE"]

            # 构建文件路径
            file_path = originals_root / directory / filename
            if not file_path.exists():
                continue

            item = MediaItem(
                uuid=uuid,
                path=str(file_path),
                filename=filename,
                is_video=(kind == 1),
                width=int(width),
                height=int(height),
                duration=float(duration),
                has_exif_camera=bool(camera_make),
            )
            items.append(item)

        conn.close()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    logger.info(f"SQLite 扫描完成，共 {len(items)} 个媒体文件")
    return items


def scan_library(library_path: Path) -> list[MediaItem]:
    """扫描图库，自动选择最佳方式"""
    items = scan_with_osxphotos(library_path)
    if items is not None:
        return items
    return scan_with_sqlite(library_path)
