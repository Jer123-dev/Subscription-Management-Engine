"""
Tweet2Moon — Event-Driven Web3 Subscription Gateway
====================================================
Main entrypoint. Starts the Telegram bot, webhook server, and all background tasks.

Run with:
    python main.py
"""

import asyncio
from aiohttp import web

from src.utils.logger import setup_logging, get_logger
from src.utils import config
from src.core.bot import bot, dp, router
from src.database.connection import conn
from src.database.schema import initialize_schema

# ─── Import handlers to register them with the dispatcher ─────────────────
# Each module's @dp.message() and @dp.callback_query() decorators fire on import,
# registering all handlers with the shared Dispatcher instance.
from src.handlers import user_commands      # noqa: F401  — /start, /myplan, terms, plans
from src.handlers import payment            # noqa: F401  — check_payment, payment_polling
from src.handlers import admin              # noqa: F401  — /activate, /edit, /export, referrer mgmt
from src.handlers import referral           # noqa: F401  — /referral, payout FSM, payout approval
from src.handlers import channel            # noqa: F401  — join request handler, subscription checker

from src.webhooks.cryptocloud import create_webhook_app

logger = get_logger(__name__)


async def main():
    """Initialize all subsystems and start the bot."""
    # Initialize logging
    setup_logging()

    # Initialize database schema (CREATE TABLE + migrations)
    initialize_schema(conn)

    # Start webhook server for CryptoCloud
    app = create_webhook_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", config.WEBHOOK_PORT)
    await site.start()

    # Include the channel router (join request handler)
    dp.include_router(router)

    # Start background tasks
    asyncio.create_task(payment.payment_polling())
    asyncio.create_task(dp.start_polling(bot))
    asyncio.create_task(channel.subscription_checker())
    asyncio.create_task(referral.payout_reminder())

    logger.info("Bot and webhook server started.")
    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())
