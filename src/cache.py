"""
Incremental scan cache backed by SQLite.
On subsequent runs only new or modified files are re-processed.
"""

import logging
import os
import sqlite3
import time
from contextlib import contextmanager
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
                    ai_reason   TEXT,
                    is_low_value INTEGER DEFAULT 0,
                    reasons     TEXT,
                    scanned_at  REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_path ON scan_results(file_path);
                CREATE INDEX IF NOT EXISTS idx_phash ON scan_results(phash);
            """)

            cur = conn.execute("SELECT value FROM meta WHERE key='version'")
            row = cur.fetchone()
            if row is None:
                conn.execute("INSERT INTO meta VALUES ('version', ?)", (str(CACHE_VERSION),))
            elif int(row[0]) != CACHE_VERSION:
                conn.execute("DELETE FROM scan_results")
                conn.execute("UPDATE meta SET value=? WHERE key='version'", (str(CACHE_VERSION),))
                logger.info("Cache version upgraded, old data cleared")

            # Schema migration: add ai_reason column if missing (older databases)
            try:
                conn.execute("ALTER TABLE scan_results ADD COLUMN ai_reason TEXT")
                logger.info("Migration: added ai_reason column")
            except Exception:
                pass  # Column already exists

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _file_signature(self, path: str) -> tuple[float, int]:
        """Return (mtime, size) used to detect file changes."""
        try:
            stat = os.stat(path)
            return stat.st_mtime, stat.st_size
        except Exception:
            return 0.0, 0

    def load_signatures(self) -> dict:
        """Load all cached {uuid: (mtime, size)} in one query (replaces per-file is_cached calls)."""
        with self._conn() as conn:
            cur = conn.execute("SELECT uuid, file_mtime, file_size FROM scan_results")
            return {row[0]: (row[1], row[2]) for row in cur.fetchall()}

    def is_cached(self, uuid: str, path: str) -> bool:
        """Check if a single file has a valid cache entry (use load_signatures for bulk)."""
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
        """Fetch the cached scan result for a given UUID."""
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

    def save_phash(self, uuid: str, phash: str):
        """Update only the phash field without touching other columns."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE scan_results SET phash=? WHERE uuid=?",
                (phash, uuid)
            )

    def save_result(self, uuid: str, path: str, is_video: bool,
                    blur_score: float = None, exposure: str = None,
                    phash: str = None, ai_score: float = None,
                    ai_reason: str = None,
                    is_low_value: bool = False, reasons: list = None):
        """Persist a scan result to the cache."""
        mtime, size = self._file_signature(path)
        reasons_str = "|".join(reasons) if reasons else ""
        with self._conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO scan_results
                (uuid, file_path, file_mtime, file_size, is_video,
                 blur_score, exposure, phash, ai_score, ai_reason,
                 is_low_value, reasons, scanned_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (uuid, path, mtime, size, int(is_video),
                  blur_score, exposure, phash, ai_score, ai_reason,
                  int(is_low_value), reasons_str, time.time()))

    def get_all_phashes(self) -> dict[str, str]:
        """Return all cached {uuid: phash} for duplicate detection."""
        with self._conn() as conn:
            cur = conn.execute(
                "SELECT uuid, phash FROM scan_results WHERE phash IS NOT NULL AND is_video=0"
            )
            return {row[0]: row[1] for row in cur.fetchall()}

    def get_low_value_results(self) -> list[dict]:
        """Return all low-value entries, used for report generation and reclassification."""
        with self._conn() as conn:
            cur = conn.execute(
                "SELECT * FROM scan_results WHERE is_low_value=1 ORDER BY scanned_at DESC"
            )
            cols = [d[0] for d in cur.description]
            results = []
            for row in cur.fetchall():
                r = dict(zip(cols, row))
                r["reasons"] = r["reasons"].split("|") if r["reasons"] else []
                results.append(r)
            return results

    def stats(self) -> dict:
        """Return summary statistics from the cache."""
        with self._conn() as conn:
            total = conn.execute("SELECT COUNT(*) FROM scan_results").fetchone()[0]
            low = conn.execute("SELECT COUNT(*) FROM scan_results WHERE is_low_value=1").fetchone()[0]
            videos = conn.execute("SELECT COUNT(*) FROM scan_results WHERE is_video=1").fetchone()[0]
        return {"total": total, "low_value": low, "videos": videos}

    def clear(self):
        """Delete all cached entries."""
        with self._conn() as conn:
            conn.execute("DELETE FROM scan_results")
        logger.info("Cache cleared")
