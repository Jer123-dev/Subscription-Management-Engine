"""
Bot and Dispatcher initialization.
Single source of truth for the Bot, Dispatcher, and Router instances.
Fixes the duplicate Dispatcher bug from the original bot.py (lines 29 & 59).
"""

import signal
import sys
from aiogram import Bot, Dispatcher, Router
from aiogram.fsm.storage.memory import MemoryStorage
from src.utils import config


def shutdown_handler(signum, frame):
    """Handle graceful shutdown on SIGINT/SIGTERM."""
    print("🛑 Gracefully shutting down bot...")
    sys.exit(0)


signal.signal(signal.SIGINT, shutdown_handler)
signal.signal(signal.SIGTERM, shutdown_handler)

# ─── Bot & Dispatcher Initialization ──────────────────────────────────────
bot = Bot(token=config.BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
router = Router()
