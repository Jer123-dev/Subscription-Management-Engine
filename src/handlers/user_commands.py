"""
User-facing command handlers — /start, /myplan, terms acceptance, plan selection.
Extracted from bot.py lines 147-532, 678-698.
"""

import requests
from datetime import datetime, timezone
from aiogram import types, F
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder

from src.core.bot import bot, dp
from src.utils import config
from src.utils.logger import get_logger
from src.database.connection import conn, cursor
from src.database.crud import (
    user_exists, create_user, update_user_terms, has_accepted_terms,
    has_used_trial, update_invoice_id, get_or_create_referrer, record_referral,
)
from src.handlers.channel import generate_unique_invite_link

logger = get_logger(__name__)


# ─── Constants ────────────────────────────────────────────────────────────

TERMS_TEXT = (
    "👋 Welcome to *Tweet2Moon*!\n\n"
    "🚀 *Tweet2Moon* is a premium alert system that instantly notifies you when top crypto influencers tweet about memecoins — giving you a chance to act *before the pumps.*\n\n"
    "🎯 Perfect for:\n"
    "• Early memecoin hunters\n"
    "• Alpha-seeking degens\n"
    "• Fast-moving crypto communities\n\n"
    f"💰 Plans start at just ${config.TRIAL_PRICE}. Ready to get started?\n\n"
    "📝 By tapping *Agree & View Plans*, you confirm that you've read and accepted our [Terms & Conditions](https://tweet2moon.xyz/terms).\n"
)


# ─── Keyboards ────────────────────────────────────────────────────────────

def terms_keyboard():
    """Build the 'Agree & View Plans' inline keyboard."""
    kb = InlineKeyboardBuilder()
    kb.button(text="Agree & View Plans", callback_data="accept_terms")
    return kb.as_markup()


def plan_selection_keyboard():
    """Build the subscription plan selection inline keyboard."""
    kb = InlineKeyboardBuilder()

    # Trial plan (if available)
    kb.button(
        text=f"🧪 Trial - ${config.TRIAL_PRICE} for {config.TRIAL_DAYS} Days",
        callback_data="plan_trial"
    )

    # Premium plans
    for key, plan in config.PLANS.items():
        label = f"💎 {key.replace('_', ' ').title()} - ${plan['price']} for {plan['days']} Days"
        kb.button(text=label, callback_data=f"plan_{key}")

    return kb.adjust(1).as_markup()  # 1 button per row


# ─── Payment Link Creation ───────────────────────────────────────────────

def create_payment_link(price, plan_key, user_id):
    """Create a CryptoCloud invoice and return (payment_url, invoice_id)."""
    url = "https://api.cryptocloud.plus/v2/invoice/create"
    headers = {
        "Authorization": f"Token {config.CRYPTOCLOUD_API_KEY}",
        "Content-Type": "application/json"
    }
    order_id = f"{user_id}_{plan_key}_{int(datetime.now(timezone.utc).timestamp())}"
    data = {
        "shop_id": config.CRYPTOCLOUD_SHOP_ID,
        "amount": f"{price:.2f}",
        "currency": "USD",  # ✅ Must be USD or other allowed fiat currency
        "order_id": order_id,
        "custom_fields": {
            "user_id": user_id,
            "plan_key": plan_key
        },
        "email": "",
        "desc": f"{plan_key} plan subscription",
        "is_test": config.CRYPTOCLOUD_TEST_MODE  # True or False
    }

    try:
        response = requests.post(url, headers=headers, json=data, timeout=10)
        res = response.json()
        if response.status_code == 200 and res.get("status") == "success":
            result = res["result"]
            invoice_id = result["uuid"]
            payment_url = result.get("link")
            if not payment_url:
                logger.error(f"Missing 'link' in create invoice response: {res}")
                return None, None

            cursor.execute(
                "UPDATE users SET cryptocloud_invoice_id = ?, invoice_locked = 0, payment_processed = 0 WHERE user_id = ?",
                (invoice_id, user_id)
            )
            conn.commit()

            # ✅ Save invoice_id to DB
            cursor.execute(
                "UPDATE users SET cryptocloud_invoice_id = ? WHERE user_id = ?",
                (invoice_id, user_id)
            )
            conn.commit()

            return payment_url, invoice_id
        else:
            logger.error(f"CryptoCloud create_invoice failed: {res}")
            return None, None
    except Exception as e:
        logger.error(f"CryptoCloud API error: {e}")
        return None, None


# ─── Command Handlers ────────────────────────────────────────────────────

@dp.message(Command("start"))
async def start_handler(message: types.Message):
    """Handle /start command — onboarding flow with referral tracking."""
    if message.text and " " in message.text:
        payload = message.text.split(" ", 1)[1].strip()
    else:
        payload = ""

    user = message.from_user
    logger.info(f"/start from {user.id}  payload='{payload}'")

    # ── 1.  Create user row if first time ────────────────────────────────
    if not user_exists(user.id):
        create_user(user)

    # ── 2.  Referral payload (if any) ────────────────────────────────────
    if payload.startswith(config.REFERRAL_PREFIX):
        try:
            ref_tg_id = int(payload[len(config.REFERRAL_PREFIX):])
            if ref_tg_id != user.id:                       # ignore self‑ref
                get_or_create_referrer(ref_tg_id)          # already in DB utils
                record_referral(ref_tg_id, user.id)
                logger.info(f"Recorded referral: {ref_tg_id} → {user.id}")
        except ValueError:
            logger.warning(f"Bad referral payload: {payload}")

    # ── 3.  Admin shortcut ───────────────────────────────────────────────
    if user.id in config.ADMIN_IDS:
        await message.answer(
            "Welcome Admin! You can use /activate, /export, /refree_add, etc."
        )
        return

    # ── 4.  Terms flow ───────────────────────────────────────────────────
    if not has_accepted_terms(user.id):
        await message.answer(TERMS_TEXT, reply_markup=terms_keyboard(), parse_mode="Markdown")
        return

    # ── 5.  Show plan selector ───────────────────────────────────────────
    await message.answer(
        "Welcome! Please select a subscription plan:\n\n"
        "⚠️ NOTE: Switch from TRON (TRC20) to BNB Chain (USDT BEP20) for exact `$1.00` payment with lowest fees.",
        reply_markup=plan_selection_keyboard()
    )


@dp.callback_query(F.data == "accept_terms")
async def accept_terms_handler(callback: types.CallbackQuery):
    """Handle the 'Agree & View Plans' button press."""
    user_id = callback.from_user.id
    if not user_exists(user_id):
        create_user(callback.from_user)

    update_user_terms(user_id)
    await callback.message.edit_text("Thank you for accepting the terms.")
    await callback.message.answer(
       "**🎯 Choose a Subscription Plan**\n\n"
       "🧪 *Trial Plan*\n"
       "   • ${} for {} days\n\n"
       "💎 *Premium Plans*:\n"
       "{}\n\n"
       "_⚠ NOTE:Switch from TRON (TRC20) to BNB Chain (USDT BEP20) for exact $1.00 payment with lowest fees._".format(
           config.TRIAL_PRICE,
           config.TRIAL_DAYS,
           "\n".join([
               f"   • {key.replace('_', ' ').title()}: ${val['price']} for {val['days']} days"
               for key, val in config.PLANS.items()
           ])
       ),
       reply_markup=plan_selection_keyboard(),
       parse_mode="Markdown"
   )


@dp.callback_query(F.data.startswith("plan_"))
async def plan_selected_handler(callback: types.CallbackQuery):
    """Handle plan selection — create invoice and show payment instructions."""
    user_id = callback.from_user.id

    if not has_accepted_terms(user_id):
        await callback.answer("You must accept terms first.", show_alert=True)
        return

    plan_key = callback.data[len("plan_"):]

    if plan_key == "trial":
        if has_used_trial(user_id):
            await callback.answer("You have already used your trial.", show_alert=True)
            return
        price = config.TRIAL_PRICE
        days = config.TRIAL_DAYS
    else:
        plan = config.PLANS.get(plan_key)
        if not plan:
            await callback.answer("Invalid plan selected.", show_alert=True)
            return
        price = plan["price"]
        days = plan["days"]

    payment_url, invoice_id = create_payment_link(price, plan_key, user_id)
    if not payment_url:
        await callback.answer("Payment link creation failed. Try again later.", show_alert=True)
        return

    update_invoice_id(user_id, invoice_id)
    logger.info(f"Saved invoice_id={invoice_id} for user {user_id}")

    # Build keyboard with manual trigger button
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ I've Paid", callback_data=f"check_payment:{invoice_id}")

    await callback.message.edit_text(
        f"💸 **Payment Instructions**\n\n"
        f"🧾 Amount: `${price:.2f}` USD\n"
        f"🔗 Click the link below to complete your payment:\n\n"
        f"{payment_url}\n\n"
        f"📌 _Access will be granted automatically once payment is confirmed._\n"
        f"⏳ Usually takes 1–2 minutes.\n\n"

        f"🪙 **Recommended Currency Selection**\n"
        f"⚠️ By default, TRON (TRC20) is selected and shows a higher amount.\n"
        f"✅ Please **switch the network to BNB Chain (USDT BEP20)** to pay exactly `${price:.2f}` with low fees.\n\n"

        f"✅ Once payment is complete and status is marked as 'Paid' on the CryptoCloud page,\n"
        f"tap the **'I've Paid'** button to confirm, If the invite link is Not generated automatically.\n\n"

        f"⚠️ If there's any issue:\n"
        f"• Email: [tweet2moon@gmail.com](mailto:tweet2moon@gmail.com)\n"
        f"• Fill this [Google Form](https://forms.gle/TB45YQG2WnUexf6k6) with payment screenshot, Invoice ID and other Required Details!.\n"
        f"We'll verify and activate you ASAP.",
        parse_mode="Markdown",
        reply_markup=kb.as_markup()
    )


@dp.message(Command("myplan"))
async def myplan_command(message: types.Message):
    """Show the user's current subscription status."""
    user_id = message.from_user.id
    cursor.execute(
        "SELECT subscription_plan, subscription_expiry FROM users WHERE user_id=?", (user_id,))
    result = cursor.fetchone()

    if result and result[0] and result[1]:
        plan = result[0].replace("_", " ").title()
        expiry = datetime.fromisoformat(result[1])
        if expiry.tzinfo is None:
           expiry = expiry.replace(tzinfo=timezone.utc)
        days_left = (expiry - datetime.now(timezone.utc)).days
        await message.answer(
            f"📦 **Active Plan:** {plan}\n"
            f"📅 **Expires On:** {expiry.strftime('%Y-%m-%d %H:%M')} UTC\n"
            f"🕐 **Days Left:** {days_left} day(s)\n",
            parse_mode="Markdown"
        )
    else:
        await message.answer("🚫 You don't have an active subscription. Use /start to subscribe.")
