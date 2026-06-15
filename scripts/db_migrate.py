"""
Database migration and maintenance utilities.
Consolidates the one-off scripts (user.py, remove.py) into a proper CLI tool.

Usage:
    python -m scripts.db_migrate migrate              # Run all schema migrations
    python -m scripts.db_migrate remove_user <id>     # Remove a user by Telegram ID
"""

import sys
import sqlite3


DB_PATH = "users.db"


def migrate():
    """Run all pending database migrations (idempotent)."""
    print("🔄 Running database migrations...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # ─── Core users table ──────────────────────────────────────────────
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
    print("  ✅ Table 'users' ensured.")

    # ─── Column migrations ─────────────────────────────────────────────
    migrations = [
        "ALTER TABLE users ADD COLUMN invoice_locked INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN cryptocloud_invoice_id TEXT",
        "ALTER TABLE users ADD COLUMN invite_hash TEXT",
        "ALTER TABLE users ADD COLUMN payment_processed INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN last_check INTEGER DEFAULT 0",
    ]

    for sql in migrations:
        col_name = sql.split("ADD COLUMN ")[1].split(" ")[0]
        try:
            cursor.execute(sql)
            print(f"  ✅ Added column: {col_name}")
        except sqlite3.OperationalError:
            print(f"  ⏭️  Column already exists: {col_name}")

    # ─── Referral tables ──────────────────────────────────────────────
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS referrers (
        telegram_id      INTEGER PRIMARY KEY,
        commission_pct   REAL     DEFAULT 5,
        balance          REAL     DEFAULT 0,
        is_active        INTEGER  DEFAULT 1,
        created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    print("  ✅ Table 'referrers' ensured.")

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
    print("  ✅ Table 'referrals' ensured.")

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
    print("  ✅ Table 'payout_requests' ensured.")

    conn.commit()
    conn.close()
    print("\n✅ All migrations completed successfully.")


def remove_user(user_id: int):
    """Remove a user from the database by Telegram ID."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,))
    if not cursor.fetchone():
        print(f"⚠️ User {user_id} not found in database.")
        conn.close()
        return
    cursor.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()
    print(f"✅ User {user_id} fully removed from database.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Tweet2Moon — Database Migration Tool")
        print("=" * 40)
        print("Usage:")
        print("  python -m scripts.db_migrate migrate")
        print("  python -m scripts.db_migrate remove_user <telegram_id>")
        sys.exit(1)

    command = sys.argv[1]

    if command == "migrate":
        migrate()
    elif command == "remove_user":
        if len(sys.argv) != 3:
            print("Usage: python -m scripts.db_migrate remove_user <telegram_id>")
            sys.exit(1)
        try:
            remove_user(int(sys.argv[2]))
        except ValueError:
            print("❌ Invalid Telegram ID. Must be an integer.")
            sys.exit(1)
    else:
        print(f"❌ Unknown command: {command}")
        print("Available commands: migrate, remove_user")
        sys.exit(1)
