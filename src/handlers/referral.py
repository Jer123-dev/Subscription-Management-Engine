"""
Referral system handlers — /referral command, referral link display, balance check,
payout request FSM, payout approval, and payout reminder loop.
Extracted from bot.py lines 398-399, 648-675, 701-736, 1065-1108, 1112-1146.
"""

import asyncio
from datetime import datetime, timedelta
from aiogram import types, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from src.core.bot import bot, dp
from src.utils import config
from src.utils.logger import get_logger
from src.database.connection import conn, cursor

logger = get_logger(__name__)


# ─── FSM State ────────────────────────────────────────────────────────────

class PayOutState(StatesGroup):
    """FSM states for the payout wallet capture flow."""
    awaiting_wallet = State()


# ─── /referral Command ───────────────────────────────────────────────────

@dp.message(Command("referral"))
async def refrel_command(message: types.Message):
    """Show referral dashboard with stats and action buttons."""
    tg_id = message.from_user.id
    cursor.execute("SELECT is_active, balance FROM referrers WHERE telegram_id=?", (tg_id,))
    row = cursor.fetchone()
    if not row or row[0] == 0:
        return await message.answer(
            "🚫 Referral dashboard is currently restricted.\n\n"
            "👥 *Referral access is limited to a few selected partners.*\n"
            "To check if you're eligible, head over to our official Instagram page:\n"
            "📸 [@tweet2moon_official](https://instagram.com/tweet2moon_official)\n\n"
            "🔍 Refer to the *FAQs* in the *Highlights* section for more info.",
            parse_mode="Markdown"
        )

    balance = row[1]

    kb = InlineKeyboardBuilder()
    kb.button(text="1️⃣ Show referral link", callback_data="ref_show")
    kb.button(text="2️⃣ My balance",         callback_data="ref_balance")
    kb.button(text="3️⃣ Request payout",     callback_data="ref_payout")
    kb.adjust(1)   # 👈 forces 1 button per row → vertical layout
    await message.answer(
        f"👥 *Total referrals:* {cursor.execute('SELECT COUNT(*) FROM referrals WHERE referrer_id=?',(tg_id,)).fetchone()[0]}\n"
        f"💰 *Balance:* ${balance:.2f}",
        parse_mode="Markdown",
        reply_markup=kb.as_markup()
    )


# ─── Referral Callbacks ──────────────────────────────────────────────────

# ── 1. Show referral link ──────────────────────────────────────────
@dp.callback_query(F.data == "ref_show")
async def ref_show(cb: types.CallbackQuery):
    """Display the user's unique referral link."""
    tg_id = cb.from_user.id
    link  = f"https://t.me/{(await bot.me()).username}?start={config.REFERRAL_PREFIX}{tg_id}"
    await cb.answer()
    await cb.message.answer(f"🔗 *Your referral link:*\n`{link}`", parse_mode="Markdown")


# ── 2. Show balance ────────────────────────────────────────────────
@dp.callback_query(F.data == "ref_balance")
async def ref_balance(cb: types.CallbackQuery):
    """Display the user's current referral balance."""
    tg_id = cb.from_user.id
    bal   = cursor.execute(
        "SELECT balance FROM referrers WHERE telegram_id=?", (tg_id,)
    ).fetchone()[0]
    await cb.answer()
    await cb.message.answer(f"💰 Current balance: *${bal:.2f}*", parse_mode="Markdown")


# ── 3‑A  Start payout FSM ─────────────────────────────────────────
@dp.callback_query(F.data == "ref_payout")
async def ref_payout_cb(cb: types.CallbackQuery, state: FSMContext):
    """Initiate the payout request flow — check minimum balance and ask for wallet."""
    tg_id = cb.from_user.id
    bal_row = cursor.execute(
        "SELECT balance FROM referrers WHERE telegram_id=?", (tg_id,)
    ).fetchone()
    bal = bal_row[0] if bal_row else 0

    if bal < config.MIN_PAYOUT_USD:
        await cb.answer()
        return await cb.message.answer(
            f"⚠️ Minimum payout is ${config.MIN_PAYOUT_USD}. Keep referring!"
        )

    await cb.answer()
    await cb.message.answer("Please send your USDT (BEP20) wallet address:")
    await state.set_state(PayOutState.awaiting_wallet)


# ─── Wallet Capture (FSM) ────────────────────────────────────────────────

@dp.message(StateFilter(PayOutState.awaiting_wallet))
async def wallet_capture(msg: types.Message, state: FSMContext):
    """Capture the wallet address and submit the payout request."""
    wallet = msg.text.strip()
    tg_id  = msg.from_user.id

    bal_row = cursor.execute(
        "SELECT balance FROM referrers WHERE telegram_id=?", (tg_id,)
    ).fetchone()
    if not bal_row:
        await state.clear()
        return await msg.answer("🚫 You're no longer an active referrer.")
    bal = bal_row[0]

    cursor.execute(
        "INSERT INTO payout_requests(referrer_id, amount, wallet) VALUES(?,?,?)",
        (tg_id, bal, wallet)
    )
    conn.commit()

    await msg.answer(
        "✅ Payout request submitted. You'll receive funds within 24 h."
    )

    await bot.send_message(
        config.ADMIN_IDS[0],
        f"💸 *Payout request*\n"
        f"Referrer: [{tg_id}](tg://user?id={tg_id})\n"
        f"Amount: ${bal:.2f}\n"
        f"Wallet: `{wallet}`",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Approve", callback_data=f"pay_ok:{tg_id}")]
        ])
    )

    await state.clear()


# ─── Payout Approval ─────────────────────────────────────────────────────

@dp.callback_query(F.data.startswith("pay_ok:"))
async def pay_ok(cb: types.CallbackQuery):
    """Admin approves a payout request — marks as paid and zeroes the balance."""
    tg_id = int(cb.data.split(":")[1])
    cursor.execute("""SELECT id, amount, wallet FROM payout_requests
                      WHERE referrer_id=? AND is_paid=0 ORDER BY requested_at LIMIT 1""",
                   (tg_id,))
    row = cursor.fetchone()
    if not row:
        return await cb.answer("Already processed.")
    req_id, amount, wallet = row

    # (Here you would trigger the real transfer manually)

    cursor.execute("UPDATE payout_requests SET is_paid=1, approved_at=CURRENT_TIMESTAMP WHERE id=?",(req_id,))
    cursor.execute("UPDATE referrers SET balance=0 WHERE telegram_id=?", (tg_id,))
    conn.commit()

    await bot.send_message(
        tg_id,
        f"✅ *Payment sent Sucessfully!*\n"
        f"Amount: ${amount:.2f}\n"
        f"Wallet: `{wallet}`\n\n"
        "If you have any issues, drop us an e‑mail at **tweet2moon@gmail.com**.",
        parse_mode="Markdown"
    )
    await cb.answer("Marked as paid.")


# ─── Payout Reminder Loop ────────────────────────────────────────────────

async def payout_reminder():
    """Background task — reminds admins about pending payout requests older than 24h."""
    while True:
        cursor.execute("""SELECT id, referrer_id, amount, wallet, requested_at
                          FROM payout_requests
                          WHERE is_paid=0""")
        for req_id, ref_id, amt, w, req_time in cursor.fetchall():
            if datetime.now() - datetime.fromisoformat(req_time) > timedelta(hours=24):
                await bot.send_message(
                    config.ADMIN_IDS[0],
                    f"⏰ *Pending payout reminder*\nID:{req_id} Referrer:{ref_id} Amount:${amt}",
                    parse_mode="Markdown",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="✅ Approve", callback_data=f"pay_ok:{ref_id}")]
                    ])
                )
        await asyncio.sleep(3600)   # check hourly
