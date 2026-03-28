"""
增量扫描缓存：用 SQLite 存储每张照片的扫描结果
第二次运行只处理新增/修改的文件，大幅缩短运行时间
"""

import hashlib
import logging
import os
import sqlite3
import time
from pathlib import Path

logger = logging.getLogger(__name__)

CACHE_VERSION = 1
DEFAULT_CACHE_PATH = Path.home() / ".cache" / "photoclean-ai" / "scan_cache.db"


class ScanCache:
    def __init__(self, cache_path: Path = DEFAULT_CACHE_PATH):
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = str(cache_path)
        self._init_db()

    def _init_db(self):
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );

                CREATE TABLE IF NOT EXISTS scan_results (
                    uuid        TEXT PRIMARY KEY,
                    file_path   TEXT NOT NULL,
                    file_mtime  REAL NOT NULL,
                    file_size   INTEGER NOT NULL,
                    is_video    INTEGER NOT NULL,
                    blur_score  REAL,
                    exposure    TEXT,
                    phash       TEXT,
                    ai_score    REAL,
                    is_low_value INTEGER DEFAULT 0,
                    reasons     TEXT,
                    scanned_at  REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_path ON scan_results(file_path);
                CREATE INDEX IF NOT EXISTS idx_phash ON scan_results(phash);
            """)
            # 版本检查
            cur = conn.execute("SELECT value FROM meta WHERE key='version'")
            row = cur.fetchone()
            if row is None:
                conn.execute("INSERT INTO meta VALUES ('version', ?)", (str(CACHE_VERSION),))
            elif int(row[0]) != CACHE_VERSION:
                # 版本不匹配，清空重建
                conn.execute("DELETE FROM scan_results")
                conn.execute("UPDATE meta SET value=? WHERE key='version'", (str(CACHE_VERSION),))
                logger.info("缓存版本升级，已清空旧缓存")

    def _conn(self):
        return sqlite3.connect(self.db_path)

    def _file_signature(self, path: str) -> tuple[float, int]:
        """返回 (mtime, size)，用于判断文件是否变化"""
        try:
            stat = os.stat(path)
            return stat.st_mtime, stat.st_size
        except Exception:
            return 0.0, 0

    def is_cached(self, uuid: str, path: str) -> bool:
        """判断该文件是否已有有效缓存"""
        mtime, size = self._file_signature(path)
        with self._conn() as conn:
            cur = conn.execute(
                "SELECT file_mtime, file_size FROM scan_results WHERE uuid=?",
                (uuid,)
            )
            row = cur.fetchone()
            if row is None:
                return False
            return abs(row[0] - mtime) < 1.0 and row[1] == size

    def get_result(self, uuid: str) -> dict | None:
        """获取缓存的扫描结果"""
        with self._conn() as conn:
            cur = conn.execute(
                "SELECT * FROM scan_results WHERE uuid=?", (uuid,)
            )
            row = cur.fetchone()
            if row is None:
                return None
            cols = [d[0] for d in cur.description]
            result = dict(zip(cols, row))
            result["reasons"] = result["reasons"].split("|") if result["reasons"] else []
            return result

    def save_result(self, uuid: str, path: str, is_video: bool,
                    blur_score: float = None, exposure: str = None,
                    phash: str = None, ai_score: float = None,
                    is_low_value: bool = False, reasons: list = None):
        """保存扫描结果到缓存"""
        mtime, size = self._file_signature(path)
        reasons_str = "|".join(reasons) if reasons else ""
        with self._conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO scan_results
                (uuid, file_path, file_mtime, file_size, is_video,
                 blur_score, exposure, phash, ai_score,
                 is_low_value, reasons, scanned_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (uuid, path, mtime, size, int(is_video),
                  blur_score, exposure, phash, ai_score,
                  int(is_low_value), reasons_str, time.time()))

    def get_all_phashes(self) -> dict[str, str]:
        """返回所有缓存的 {uuid: phash}，用于重复检测"""
        with self._conn() as conn:
            cur = conn.execute(
                "SELECT uuid, phash FROM scan_results WHERE phash IS NOT NULL AND is_video=0"
            )
            return {row[0]: row[1] for row in cur.fetchall()}

    def stats(self) -> dict:
        """返回缓存统计信息"""
        with self._conn() as conn:
            total = conn.execute("SELECT COUNT(*) FROM scan_results").fetchone()[0]
            low = conn.execute("SELECT COUNT(*) FROM scan_results WHERE is_low_value=1").fetchone()[0]
            videos = conn.execute("SELECT COUNT(*) FROM scan_results WHERE is_video=1").fetchone()[0]
        return {"total": total, "low_value": low, "videos": videos}

    def clear(self):
        """清空所有缓存"""
        with self._conn() as conn:
            conn.execute("DELETE FROM scan_results")
        logger.info("缓存已清空")
