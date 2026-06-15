"""
Database CRUD operations for user management, subscriptions, and referrals.
All functions preserve their exact original signatures from bot.py for drop-in compatibility.
"""

from datetime import datetime, timedelta, timezone
from aiogram import types
from src.utils.retry import with_retry
from src.database.connection import conn, cursor
from src.utils import config
from src.utils.logger import get_logger

logger = get_logger(__name__)


# ─── User CRUD ────────────────────────────────────────────────────────────

@with_retry()
def user_exists(user_id):
    """Check if a user exists in the database."""
    cursor.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,))
    return cursor.fetchone() is not None


@with_retry()
def create_user(user: types.User):
    """Insert a new user row (ignores if already exists)."""
    cursor.execute("""
    INSERT OR IGNORE INTO users(user_id, username, first_name, last_name)
    VALUES (?, ?, ?, ?)""",
    (user.id, user.username, user.first_name, user.last_name))
    conn.commit()


@with_retry()
def update_user_terms(user_id):
    """Mark a user as having accepted the terms."""
    cursor.execute(
        "UPDATE users SET accepted_terms=1 WHERE user_id=?", (user_id,))
    conn.commit()


@with_retry()
def has_accepted_terms(user_id):
    """Check if a user has accepted the terms."""
    cursor.execute(
        "SELECT accepted_terms FROM users WHERE user_id=?", (user_id,))
    res = cursor.fetchone()
    return res and res[0] == 1


@with_retry()
def get_user_subscription_expiry(user_id):
    """Get the subscription expiry datetime for a user (timezone-aware)."""
    cursor.execute(
        "SELECT subscription_expiry FROM users WHERE user_id=?", (user_id,))
    res = cursor.fetchone()
    if res and res[0]:
        expiry = datetime.fromisoformat(res[0])
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        return expiry
    return None


@with_retry()
def update_subscription(user_id, plan_key, days, invoice_id=None):
    """Activate or renew a user's subscription."""
    expiry = datetime.now(timezone.utc) + timedelta(days=days)
    cursor.execute("""
    UPDATE users SET subscription_plan=?, subscription_expiry=?, cryptocloud_invoice_id=?
    WHERE user_id=?
    """, (plan_key, expiry.isoformat(), invoice_id, user_id))
    conn.commit()


@with_retry()
def mark_trial_used(user_id):
    """Mark the user's trial as consumed."""
    cursor.execute("UPDATE users SET trial_used=1 WHERE user_id=?", (user_id,))
    conn.commit()


@with_retry()
def has_used_trial(user_id):
    """Check if a user has already used their trial."""
    cursor.execute("SELECT trial_used FROM users WHERE user_id=?", (user_id,))
    res = cursor.fetchone()
    return res and res[0] == 1


@with_retry()
def update_invoice_id(user_id, invoice_id):
    """Store the NowPayments/CryptoCloud invoice ID for a user."""
    cursor.execute(
        "UPDATE users SET nowpayments_invoice_id=? WHERE user_id=?", (invoice_id, user_id))
    conn.commit()


@with_retry()
def get_user_by_invoice(invoice_id):
    """Look up a user_id by their NowPayments invoice ID."""
    cursor.execute(
        "SELECT user_id FROM users WHERE nowpayments_invoice_id=?", (invoice_id,))
    res = cursor.fetchone()
    return res[0] if res else None


# ─── Referral Helpers ─────────────────────────────────────────────────────

def get_or_create_referrer(tg_id: int, pct: float = config.DEFAULT_COMM_PCT):
    """Ensure a referrer row exists for the given Telegram ID."""
    cursor.execute("INSERT OR IGNORE INTO referrers(telegram_id, commission_pct) VALUES(?, ?)",
                   (tg_id, pct))
    conn.commit()


def record_referral(referrer_id: int, user_id: int):
    """Record a referral relationship between two users."""
    cursor.execute("""INSERT OR IGNORE INTO referrals(referrer_id, referred_id)
                      VALUES (?, ?)""", (referrer_id, user_id))
    conn.commit()


def credit_commission(referred_id: int, price: float):
    """Credit referral commission to the referrer when a referred user pays."""
    cursor.execute("SELECT referrer_id FROM referrals WHERE referred_id=?",
                   (referred_id,))
    row = cursor.fetchone()
    if not row:
        return
    referrer_id = row[0]

    cursor.execute("SELECT commission_pct FROM referrers WHERE telegram_id=? AND is_active=1",
                   (referrer_id,))
    row = cursor.fetchone()
    if not row:
        return
    pct = row[0] or config.DEFAULT_COMM_PCT
    amount = round(price * pct / 100, 2)

    cursor.execute("UPDATE referrers SET balance = balance + ? WHERE telegram_id=?",
                   (amount, referrer_id))
    cursor.execute("""UPDATE referrals
                         SET commission=?, status='paid'
                       WHERE referrer_id=? AND referred_id=?""",
                   (amount, referrer_id, referred_id))
    conn.commit()
