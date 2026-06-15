"""
Environment-based configuration loader for Tweet2Moon.
All sensitive values are read from .env via python-dotenv.
Attribute names are preserved 1:1 from the original config.py for drop-in compatibility.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ─── Telegram ─────────────────────────────────────────────────────────────
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
CHANNEL_ID = int(os.getenv("CHANNEL_ID", "0"))
ADMIN_IDS = [int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]

# Expiry for invite link in seconds (e.g., 24 hours)
INVITE_LINK_EXPIRY_SECONDS = int(os.getenv("INVITE_LINK_EXPIRY_SECONDS", "86400"))

# ─── CryptoCloud Payment Gateway ─────────────────────────────────────────
CRYPTOCLOUD_API_KEY = os.getenv("CRYPTOCLOUD_API_KEY", "")
CRYPTOCLOUD_SHOP_ID = os.getenv("CRYPTOCLOUD_SHOP_ID", "")
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "/cryptocloud_webhook")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
CRYPTOCLOUD_TEST_MODE = os.getenv("CRYPTOCLOUD_TEST_MODE", "true").lower() in ("true", "1", "yes")

# ─── Webhook Server ──────────────────────────────────────────────────────
WEBHOOK_HOST = os.getenv("WEBHOOK_HOST", "https://webhooks.yourdomain.com")
WEBHOOK_URL = WEBHOOK_HOST + WEBHOOK_PATH
WEBHOOK_PORT = int(os.getenv("WEBHOOK_PORT", "8080"))

# ─── Subscription Plans ──────────────────────────────────────────────────
TRIAL_PRICE = float(os.getenv("TRIAL_PRICE", "1.0"))
TRIAL_DAYS = int(os.getenv("TRIAL_DAYS", "3"))
CURRENCY = os.getenv("CURRENCY", "USD")

PLANS = {
    "10usd_1month": {"price": 10.0, "days": 30},
    "49usd_6months": {"price": 49.0, "days": 180},
    "99usd_1year": {"price": 99.0, "days": 365},
}

# ─── Referral Settings ───────────────────────────────────────────────────
REFERRAL_PREFIX = os.getenv("REFERRAL_PREFIX", "ref_")        # !DON'T change once links are live
DEFAULT_COMM_PCT = float(os.getenv("DEFAULT_COMM_PCT", "5"))  # %
MIN_PAYOUT_USD = float(os.getenv("MIN_PAYOUT_USD", "1"))
