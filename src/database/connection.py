"""
SQLite connection factory with WAL-mode performance tuning.
Provides module-level conn/cursor for backward compatibility with the original monolith.
"""

import sqlite3
from src.utils.logger import get_logger

logger = get_logger(__name__)

DB_PATH = "users.db"


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """Create and return a performance-tuned SQLite connection."""
    connection = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
    cur = connection.cursor()
    # 🔧 Performance tuning for SQLite (safe for async-heavy bots)
    cur.execute("PRAGMA journal_mode=WAL;")
    cur.execute("PRAGMA synchronous=NORMAL;")
    cur.execute("PRAGMA temp_store=MEMORY;")
    cur.execute("PRAGMA cache_size=10000;")
    connection.commit()
    logger.info(f"SQLite connection established: {db_path} (WAL mode)")
    return connection


# Module-level shared connection and cursor
conn = get_connection()
cursor = conn.cursor()
