"""
Database schema initialization and column migrations.
Consolidates all CREATE TABLE and ALTER TABLE statements from bot.py and user.py.
"""

import sqlite3
from src.utils.logger import get_logger

logger = get_logger(__name__)


def initialize_schema(conn: sqlite3.Connection) -> None:
    """Create all tables and run column migrations. Safe to call repeatedly."""
    cursor = conn.cursor()

    # ─── Core users table ──────────────────────────────────────────────────
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        last_name TEXT,
        accepted_terms INTEGER DEFAULT 0,
        trial_used INTEGER DEFAULT 0,
        subscription_plan TEXT,
        subscription_expiry TEXT,
        nowpayments_invoice_id TEXT,
        invite_link TEXT
    )
    """)

    # ─── Column migrations (safe ALTER TABLE — idempotent) ─────────────────
    _add_column(cursor, "users", "invoice_locked INTEGER DEFAULT 0")
    _add_column(cursor, "users", "cryptocloud_invoice_id TEXT")
    _add_column(cursor, "users", "invite_hash TEXT")
    _add_column(cursor, "users", "payment_processed INTEGER DEFAULT 0")
    _add_column(cursor, "users", "last_check INTEGER DEFAULT 0")  # from user.py

    # ─── Referral tables ──────────────────────────────────────────────────
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS referrers (
        telegram_id      INTEGER PRIMARY KEY,
        commission_pct   REAL     DEFAULT 5,
        balance          REAL     DEFAULT 0,
        is_active        INTEGER  DEFAULT 1,
        created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS referrals (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_id      INTEGER,
        referred_id      INTEGER,
        joined_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        commission       REAL DEFAULT 0,
        status           TEXT DEFAULT 'pending'   -- pending | paid
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS payout_requests (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_id      INTEGER,
        amount           REAL,
        wallet           TEXT,
        requested_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        approved_at      TIMESTAMP,
        is_paid          INTEGER DEFAULT 0
    )
    """)

    conn.commit()
    logger.info("Database schema initialized successfully.")


def _add_column(cursor, table: str, column_def: str) -> None:
    """Safely add a column to a table, ignoring if it already exists."""
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column_def}")
    except sqlite3.OperationalError:
        pass  # Column already exists
