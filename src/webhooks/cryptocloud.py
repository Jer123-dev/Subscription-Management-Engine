"""
CryptoCloud webhook handler — Event-Driven payment callback ingestion.
This is the core of the Event-Driven Architecture: CryptoCloud POSTs to this
endpoint when a payment status changes, triggering subscription activation.
Extracted from bot.py lines 1150-1214.
"""

from aiohttp import web
from src.core.bot import bot
from src.utils import config
from src.utils.logger import get_logger
from src.database.connection import conn, cursor
from src.database.crud import (
    update_subscription, mark_trial_used, credit_commission,
)
from src.handlers.channel import generate_unique_invite_link

logger = get_logger(__name__)


async def cryptocloud_webhook(request):
    """
    Handle incoming CryptoCloud payment webhook callbacks.
    Flow: CryptoCloud (HTTPS) → Nginx reverse proxy → this handler (localhost:8080).
    """
    try:
        data = await request.post()  # ⬅️ Parse form-encoded data (not JSON)
        logger.info(f"📩 CryptoCloud Webhook received: {dict(data)}")
    except Exception as e:
        logger.error(f"❌ Failed to parse webhook: {e}")
        return web.Response(text="Invalid webhook", status=400)

    status = data.get("status")
    if status != "success":
        return web.Response(text="Ignored non-success status")

    order_id = data.get("order_id")
    if not order_id:
        return web.Response(text="Missing order_id", status=400)

    try:
        user_id, plan_key, _ = order_id.split("_", 2)
        user_id = int(user_id)
    except Exception as e:
        logger.error(f"Failed to parse order_id: {e}")
        return web.Response(text="Invalid order_id", status=400)

    if plan_key == "trial":
        days = config.TRIAL_DAYS
        mark_trial_used(user_id)
    else:
        days = config.PLANS.get(plan_key, {}).get("days", 30)

    update_subscription(user_id, plan_key, days)
    invite_link = await generate_unique_invite_link(user_id)
    price_charged = (config.TRIAL_PRICE if plan_key == "trial"
                     else config.PLANS.get(plan_key, {}).get("price", 0))
    credit_commission(user_id, price_charged)


    try:
        await bot.send_message(
            user_id,
            f"✅ *Subscription Activated!*\n\n"
            f"🎉 You're now subscribed to the *{plan_key.replace('_', ' ').title()}* plan for *{days} days*.\n\n"
            f"🔗 *Join the Channel Now:*\n{invite_link}\n\n"
            "📋 *Want to view your subscription details later?*\n"
            "Just send the /myplan command anytime.\n\n"
            "_Need help? Reach out at tweet2moon@gmail.com_",
            parse_mode="Markdown"
        )

        # ✅ ONLY LOCK HERE if everything above succeeded
        cursor.execute(
            "UPDATE users SET payment_processed = 1, invoice_locked = 1 WHERE user_id = ?",
            (user_id,)
        )
        conn.commit()

    except Exception as e:
        logger.error(f"Failed to notify user {user_id}: {e}")

    cursor.execute(
        "UPDATE users SET payment_processed = 1 WHERE user_id = ?",
        (user_id,)
    )
    conn.commit()

    return web.Response(text="OK")


def create_webhook_app() -> web.Application:
    """Create and configure the aiohttp web application for webhook ingestion."""
    app = web.Application()
    app.router.add_post(config.WEBHOOK_PATH, cryptocloud_webhook)
    return app
