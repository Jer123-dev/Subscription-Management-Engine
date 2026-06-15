"""
Payment verification handlers — manual 'I've Paid' check and background payment polling loop.
Extracted from bot.py lines 535-645, 1217-1299.
"""

import asyncio
import time
import requests
from aiogram import types, F
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from src.core.bot import bot, dp
from src.utils import config
from src.utils.logger import get_logger
from src.database.connection import conn, cursor
from src.database.crud import (
    update_subscription, mark_trial_used, credit_commission,
)
from src.handlers.channel import generate_unique_invite_link

logger = get_logger(__name__)


@dp.callback_query(F.data.startswith("check_payment:"))
async def check_payment_handler(callback: types.CallbackQuery):
    """Handle the 'I've Paid' button — verify payment status via CryptoCloud API."""
    invoice_id = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id

    cursor.execute(
        "SELECT invoice_locked FROM users WHERE user_id = ?",
        (user_id,)
    )
    row = cursor.fetchone()
    if row and row[0] == 1:
        await callback.message.answer("⚠️ This invoice has already been used. If you believe this is an error, contact support.")
        return

    await callback.answer("🔍 Checking payment status…")

    url = "https://api.cryptocloud.plus/v2/invoice/merchant/info"
    headers = {
        "Authorization": f"Token {config.CRYPTOCLOUD_API_KEY}",
        "Content-Type": "application/json"
    }
    try:
        resp = requests.post(url, headers=headers, json={"uuids": [invoice_id]}, timeout=10)
        if resp.status_code != 200:
            return await callback.message.answer(
                "❌ Unable to check payment right now. Please try again in a few moments."
            )

        data = resp.json()
        if not data.get("result"):
            return await callback.message.answer("❌ Invoice not found or invalid.")

        invoice = data["result"][0]
        status = invoice.get("status")
        order_id = invoice.get("order_id", "")

    except Exception as e:
        logger.error(f"Failed to parse payment status for invoice {invoice_id}: {e}")
        await callback.message.answer("⚠️ Unexpected error. Please contact support.")
        return

    if status == "paid":
        try:
            _, plan_key, _ = order_id.split("_", 2)
        except ValueError:
            plan_key = "manual_activation"

        days = (
            config.TRIAL_DAYS
            if plan_key == "trial"
            else config.PLANS.get(plan_key, {}).get("days", 30)
        )
        if plan_key == "trial":
            mark_trial_used(user_id)

        update_subscription(user_id, plan_key, days)
        cursor.execute("UPDATE users SET payment_processed = 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        price_charged = (config.TRIAL_PRICE if plan_key == "trial"
                         else config.PLANS.get(plan_key, {}).get("price", 0))
        credit_commission(user_id, price_charged)


        invite_link = await generate_unique_invite_link(user_id)
        await callback.message.edit_text(
            "✅ *Subscription Activated!*\n\n"
            f"🎉 You're now subscribed to the *{plan_key.replace('_',' ').title()}* plan "
            f"for *{days} days*.\n\n"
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
    else:
        current_time = int(time.time())

        # Check last click timestamp
        cursor.execute("SELECT last_check FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        last_check = row[0] if row else 0

        # If user spams within 60 seconds
        if current_time - last_check < 60:
            await callback.answer("⏳ You're checking too frequently. Please wait 1 minute before trying again.", show_alert=True)
            return

        # Update last_check timestamp
        cursor.execute("UPDATE users SET last_check = ? WHERE user_id = ?", (current_time, user_id))
        conn.commit()

        await callback.message.answer(
            "❌ *Payment Not Yet Done.*\n"
            "We couldn't detect a successful transaction for your invoice.\n\n"
            "🔄 Please try again in a few minutes **after payment is completed**.\n"
            "If you haven't paid yet, go back to the payment link and complete it first.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(
                    text="✅ I've Paid",
                    callback_data=f"check_payment:{invoice_id}"
                )]
            ])
        )


async def payment_polling():
    """Background task — periodically polls CryptoCloud for unpaid invoices and activates subscriptions."""
    while True:
        cursor.execute("""
            SELECT user_id, cryptocloud_invoice_id FROM users
            WHERE cryptocloud_invoice_id IS NOT NULL
              AND subscription_expiry IS NULL
              AND payment_processed = 0
        """)
        for user_id, invoice_id in cursor.fetchall():
            # ✅ Lock check
            cursor.execute("SELECT invoice_locked FROM users WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            if row and row[0] == 1:
                continue  # skip already processed invoice

            poll_url = "https://api.cryptocloud.plus/v2/invoice/merchant/info"
            headers = {
                "Authorization": f"Token {config.CRYPTOCLOUD_API_KEY}",
                "Content-Type": "application/json"
            }
            try:
                resp = requests.post(poll_url, headers=headers, json={"uuids": [invoice_id]}, timeout=10)
                if resp.status_code != 200:
                    logger.error(f"Polling error HTTP {resp.status_code}: {resp.text}")
                    continue

                data = resp.json()
                if not data.get("result"):
                    logger.warning(f"No result returned for invoice {invoice_id}")
                    continue

                invoice = data["result"][0]
                status = invoice.get("status")
                order_id = invoice.get("order_id", "")

                if status != "paid":
                    continue  # not yet paid

                try:
                    _, plan_key, _ = order_id.split("_", 2)
                except ValueError:
                    plan_key = "manual_activation"

                days = (
                    config.TRIAL_DAYS
                    if plan_key == "trial"
                    else config.PLANS.get(plan_key, {}).get("days", 30)
                )

                if plan_key == "trial":
                    mark_trial_used(user_id)

                update_subscription(user_id, plan_key, days)
                cursor.execute("UPDATE users SET payment_processed=1 WHERE user_id=?", (user_id,))
                conn.commit()
                price_charged = (config.TRIAL_PRICE if plan_key == "trial"
                                 else config.PLANS.get(plan_key, {}).get("price", 0))
                credit_commission(user_id, price_charged)


                invite_link = await generate_unique_invite_link(user_id)
                await bot.send_message(
                    user_id,
                    "✅ *Subscription Activated!*\n\n"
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
                logger.error(f"Polling error for user {user_id}: {e}")

        await asyncio.sleep(60)
