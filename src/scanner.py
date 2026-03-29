"""
Scan a Photos library and return metadata for all photos and videos.
Prefers direct SQLite access (no FD leak); falls back to osxphotos.
"""

import os
import sqlite3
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
    duration: float = 0.0          # seconds (videos only)
    has_exif_camera: bool = True   # False suggests a screenshot
    is_native_screenshot: bool = False  # Set by Photos metadata bitmask
    score: float = 1.0
    reasons: list = field(default_factory=list)


def find_photos_library(custom_path: str = "") -> Optional[Path]:
    if custom_path:
        p = Path(custom_path).expanduser()
        if p.exists():
            return p
        logger.error(f"Specified library path does not exist: {custom_path}")
        return None

    # Default library name on macOS with Chinese locale is "照片图库.photoslibrary"
    for name in ("照片图库.photoslibrary", "Photos Library.photoslibrary"):
        default = Path.home() / "Pictures" / name
        if default.exists():
            return default

    for candidate in Path.home().glob("Pictures/*.photoslibrary"):
        return candidate

    logger.error("Photos library not found. Set photos_library in config.yaml.")
    return None


def _get_duration(p) -> float:
    """Retrieve video duration across different osxphotos versions."""
    for attr in ("duration", "video_duration", "length"):
        val = getattr(p, attr, None)
        if val is not None:
            try:
                return float(val)
            except (TypeError, ValueError):
                continue
    return 0.0


def scan_with_osxphotos(library_path: Path) -> Optional[list[MediaItem]]:
    """Scan using the osxphotos library."""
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
                duration=_get_duration(p),
                has_exif_camera=bool(
                    getattr(p, "camera_make", None) or getattr(p, "camera_model", None)
                ),
                is_native_screenshot=bool(
                    getattr(p, "screenshot", False) or getattr(p, "screen_recording", False)
                ),
            )
            items.append(item)
        logger.info(f"osxphotos scan complete: {len(items)} media items")
        del db
        return items
    except Exception as e:
        logger.warning(f"osxphotos scan failed: {e}, falling back to SQLite")
        return None


def scan_with_sqlite(library_path: Path) -> list[MediaItem]:
    """Read Photos.sqlite directly (compatible with macOS 15+, no FD leaks)."""
    db_path = library_path / "database" / "Photos.sqlite"
    if not db_path.exists():
        db_path = library_path / "Database" / "Photos.sqlite"
    if not db_path.exists():
        raise FileNotFoundError(f"Photos database not found: {db_path}")

    # Copy the database to a temp location since it may be locked
    import shutil, tempfile
    tmp_dir = tempfile.mkdtemp()
    tmp_db = os.path.join(tmp_dir, "Photos.sqlite")
    shutil.copy2(str(db_path), tmp_db)

    for ext in ["-wal", "-shm"]:
        src = str(db_path) + ext
        if os.path.exists(src):
            shutil.copy2(src, tmp_db + ext)

    items = []
    try:
        conn = sqlite3.connect(tmp_db)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        # Detect available columns (schema differs across macOS versions)
        cur.execute("PRAGMA table_info(ZADDITIONALASSETATTRIBUTES)")
        attr_cols = {row[1] for row in cur.fetchall()}
        camera_col = next(
            (c for c in ("ZCAMERAMAKE", "ZCAMERAMODEL", "ZMODEL") if c in attr_cols),
            None
        )

        cur.execute("PRAGMA table_info(ZASSET)")
        asset_cols = {row[1] for row in cur.fetchall()}

        if camera_col:
            camera_select = f", ZADDITIONALASSETATTRIBUTES.{camera_col} AS ZCAMERA"
            camera_join = "LEFT JOIN ZADDITIONALASSETATTRIBUTES ON ZASSET.Z_PK = ZADDITIONALASSETATTRIBUTES.ZASSET"
        else:
            camera_select = ", NULL AS ZCAMERA"
            camera_join = ""

        # PHAssetMediaSubtypePhotoScreenshot = 1<<3 = 8
        # PHAssetMediaSubtypeVideoScreenRecording = 1<<7 = 128
        subtype_col = "ZASSET.ZMEDIASUBTYPES" if "ZMEDIASUBTYPES" in asset_cols else "0"

        cur.execute(f"""
            SELECT
                ZASSET.ZUUID,
                ZASSET.ZDIRECTORY,
                ZASSET.ZFILENAME,
                ZASSET.ZKIND,
                ZASSET.ZWIDTH,
                ZASSET.ZHEIGHT,
                ZASSET.ZDURATION,
                {subtype_col} AS ZMEDIASUBTYPES
                {camera_select}
            FROM ZASSET
            {camera_join}
            WHERE ZASSET.ZTRASHEDSTATE = 0
              AND ZASSET.ZHIDDEN = 0
        """)

        originals_root = library_path / "originals"
        if not originals_root.exists():
            originals_root = library_path / "Masters"

        for row in cur.fetchall():
            uuid = row["ZUUID"] or ""
            directory = row["ZDIRECTORY"] or ""
            filename = row["ZFILENAME"] or ""
            kind = row["ZKIND"] or 0       # 0=photo, 1=video
            width = row["ZWIDTH"] or 0
            height = row["ZHEIGHT"] or 0
            duration = row["ZDURATION"] or 0.0
            camera = row["ZCAMERA"]
            media_subtypes = int(row["ZMEDIASUBTYPES"] or 0)
            is_screenshot_flag = bool(media_subtypes & 8) or bool(media_subtypes & 128)

            file_path = originals_root / directory / filename
            if not file_path.exists():
                continue

            items.append(MediaItem(
                uuid=uuid,
                path=str(file_path),
                filename=filename,
                is_video=(kind == 1),
                width=int(width),
                height=int(height),
                duration=float(duration),
                has_exif_camera=bool(camera),
                is_native_screenshot=is_screenshot_flag,
            ))

        conn.close()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    logger.info(f"SQLite scan complete: {len(items)} media items")
    return items


def scan_library(library_path: Path) -> list[MediaItem]:
    """Scan the library, preferring SQLite (no FD leaks), falling back to osxphotos."""
    try:
        return scan_with_sqlite(library_path)
    except Exception as e:
        logger.warning(f"SQLite scan failed: {e}, trying osxphotos")
    items = scan_with_osxphotos(library_path)
    if items is not None:
        return items
    raise RuntimeError("All scan methods failed. Check library path and permissions.")
