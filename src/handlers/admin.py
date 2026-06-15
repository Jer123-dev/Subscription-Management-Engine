"""
Admin command handlers — /activate, /edit, /export, /refree_add, /refree_remove, /export_refree.
Extracted from bot.py lines 759-1007.
"""

import os
from datetime import datetime, timedelta, timezone
from aiogram import types
from aiogram.filters import Command

from src.core.bot import bot, dp
from src.utils import config
from src.utils.logger import get_logger
from src.database.connection import conn, cursor
from src.database.crud import update_subscription
from src.handlers.channel import (
    generate_unique_invite_link, remove_user_from_channel,
)

logger = get_logger(__name__)


@dp.message(Command("activate"))
async def activate_command(message: types.Message):
    """Admin command to manually activate a user's subscription."""
    if message.from_user.id not in config.ADMIN_IDS:
        return
    args = message.text.split()[1:]
    if len(args) != 2:
        await message.answer("Usage: /activate <user_id> <days>")
        return
    try:
        user_id = int(args[0])
        days = int(args[1])
    except:
        await message.answer("Invalid parameters.")
        return

    update_subscription(user_id, "manual_activation", days)
    invite_link = await generate_unique_invite_link(user_id)
    if invite_link:
        await message.answer(
            f"User {user_id} activated for {days} days.\n\n"
            f"🔗 Invite Link:\n{invite_link} (expires in {config.INVITE_LINK_EXPIRY_SECONDS // 60} mins)"
        )
        try:
            await bot.send_message(
                user_id,
                f"✅ **Manual Activation Done**\n\n"
                f"Your access has been activated by an admin for **{days} days**.\n"
                f"Click the link below to join the channel:\n\n"
                f"{invite_link}\n\n"
                "📋 *Want to view your subscription details later?*\n"
                "Just send the /myplan command anytime.\n\n"
                f"Need help? Contact: tweet2moon@gmail.com",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"❌ Could not DM user {user_id}: {e}")
            await message.answer(
               f"⚠️ Could not deliver the invite link to user {user_id}.\n"
               f"Reason: {e}\n"
               f"Ask them to message the bot first with /start."
            )
    else:
        await message.answer(f"Failed to generate invite link for {user_id}.")


@dp.message(Command("export"))
async def export_command(message: types.Message):
    """Admin command to export all user data as CSV."""
    if message.from_user.id not in config.ADMIN_IDS:
        return

    # Fetch all user data
    cursor.execute("SELECT user_id, username, first_name, last_name, accepted_terms, trial_used, subscription_plan, subscription_expiry FROM users")
    rows = cursor.fetchall()

    # Write to a temp CSV file
    filename = f"user_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    filepath = f"/tmp/{filename}"
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("user_id,username,first_name,last_name,accepted_terms,trial_used,subscription_plan,subscription_expiry\n")
        for row in rows:
            f.write(",".join([str(item) if item is not None else "" for item in row]) + "\n")

    # Send the file
    await message.answer_document(types.FSInputFile(filepath))

    # Clean up after sending
    os.remove(filepath)


@dp.message(Command("edit"))
async def edit_command(message: types.Message):
    """Admin command to edit user subscriptions (remove, setdays, marktrial, resettrial)."""
    if message.from_user.id not in config.ADMIN_IDS:
        return

    parts = message.text.split()
    if len(parts) < 3:
        await message.answer(
            "Usage:\n"
            "`/edit <user_id> remove`\n"
            "`/edit <user_id> setdays <days>`\n"
            "`/edit <user_id> marktrial`\n"
            "`/edit <user_id> resettrial`",
            parse_mode="Markdown"
        )
        return

    user_id = int(parts[1])
    action  = parts[2]

    if action == "remove":
        # 🔍 Fetch invite hash
        cursor.execute("SELECT invite_hash FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        invite_hash = row[0] if row else None

        # ❌ Revoke invite link if it exists
        if invite_hash:
            try:
                await bot.revoke_chat_invite_link(
                    chat_id=config.CHANNEL_ID,
                    invite_link=f"https://t.me/+{invite_hash}"
                )
                logger.info(f"Revoked invite link for removed user {user_id}")
            except Exception as e:
                logger.warning(f"Failed to revoke invite link for {user_id}: {e}")

        # 🚫 Remove user from channel
        await remove_user_from_channel(user_id)

        # 🧹 Clear subscription and invite_hash
        cursor.execute(
            "UPDATE users SET subscription_plan=NULL, subscription_expiry=NULL, invite_hash=NULL WHERE user_id=?",
            (user_id,)
        )
        conn.commit()

        await message.answer(
            f"❌ User `{user_id}` subscription has been removed.",
            parse_mode="Markdown"
        )

    elif action == "setdays" and len(parts) == 4:
        days = int(parts[3])
        new_expiry = datetime.now(timezone.utc) + timedelta(days=days)
        cursor.execute(
            "UPDATE users SET subscription_plan='manual_activation', subscription_expiry=? WHERE user_id=?",
            (new_expiry.isoformat(), user_id)
        )
        conn.commit()
        await message.answer(
            f"⏳ User `{user_id}` subscription reset to expire in *{days} days* "
            f"on `{new_expiry.strftime('%Y-%m-%d %H:%M UTC')}`.",
            parse_mode="Markdown"
        )

    elif action == "marktrial":
        cursor.execute(
            "UPDATE users SET trial_used = 1 WHERE user_id = ?",
            (user_id,)
        )
        conn.commit()
        await message.answer(
            f"✅ User `{user_id}` trial has been marked as used.",
            parse_mode="Markdown"
        )

    elif action == "resettrial":
        cursor.execute(
            "UPDATE users SET trial_used = 0 WHERE user_id = ?",
            (user_id,)
        )
        conn.commit()
        await message.answer(
            f"🔄 User `{user_id}` trial has been reset (can use trial again).",
            parse_mode="Markdown"
        )

    else:
        await message.answer(
            "Unknown action. Use `remove`, `setdays`, `marktrial`, or `resettrial`.",
            parse_mode="Markdown"
        )


@dp.message(Command("refree_add"))
async def add_referrer(message: types.Message):
    """Admin command to enroll a new referral partner."""
    if message.from_user.id not in config.ADMIN_IDS:
        return

    args = message.text.split()
    if len(args) != 3:
        await message.answer("Usage: /refree_add <telegram_id> <percent>")
        return

    try:
        tg_id = int(args[1])
        percent = float(args[2])
        if not (0 <= percent <= 100):
            raise ValueError("Invalid percent")
    except Exception:
        await message.answer("Invalid format. Example: /refree_add 123456789 5")
        return

    # ── Correct field names for our schema ──────────────────────────
    # 1) ensure a row exists
    cursor.execute(
        "INSERT OR IGNORE INTO referrers (telegram_id, commission_pct) VALUES (?, ?)",
        (tg_id, percent)
    )
    # 2) keep it active & update commission %
    cursor.execute(
        "UPDATE referrers SET commission_pct = ?, is_active = 1 WHERE telegram_id = ?",
        (percent, tg_id)
    )
    conn.commit()

    # ✅ Send the referral link directly to the user
    try:
        bot_username = (await bot.me()).username
        referral_link = f"https://t.me/{bot_username}?start={config.REFERRAL_PREFIX}{tg_id}"
        await bot.send_message(
            tg_id,
            "🎉 You've been enrolled as a Tweet2Moon partner!\n"
            f"Here's your unique referral link:\n\n{referral_link}\n\n"
            "💸 You'll earn commissions automatically for successful referrals.\n"
            "Track stats and request payouts anytime using /referral."
        )
    except Exception as e:
        await message.answer(f"✅ Referrer added. But couldn't DM the user: {e}")
        return

    await message.answer(f"✅ Referrer `{tg_id}` added with {percent}% share and link sent.", parse_mode="Markdown")


@dp.message(Command("refree_remove"))
async def ref_remove(msg: types.Message):
    """Admin command to deactivate a referral partner."""
    if msg.from_user.id not in config.ADMIN_IDS:
        return
    try:
        _, tg_id = msg.text.split()
        tg_id = int(tg_id)
    except:
        return await msg.answer("Usage: /refree_remove <telegram_id>")
    cursor.execute("UPDATE referrers SET is_active=0 WHERE telegram_id=?", (tg_id,))
    conn.commit()
    await msg.answer(f"🚫 Referrer {tg_id} de‑activated.")


@dp.message(Command("export_refree"))
async def export_ref(msg: types.Message):
    """Admin command to export referrer stats as CSV."""
    if msg.from_user.id not in config.ADMIN_IDS:
        return
    rows = cursor.execute("""
        SELECT r.telegram_id,
               (SELECT COUNT(*) FROM referrals WHERE referrer_id=r.telegram_id)      AS total_refs,
               (SELECT COUNT(*) FROM referrals
                 WHERE referrer_id=r.telegram_id
                   AND joined_at >= datetime('now','-7 day'))                        AS refs7d,
               r.balance
        FROM referrers r
    """).fetchall()

    fname = f"referrers_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    path  = f"/tmp/{fname}"
    with open(path,"w") as f:
        f.write("telegram_id,total_refs,refs_last_7d,balance\n")
        for row in rows:
            f.write(",".join(map(str,row))+"\n")

    await msg.answer_document(types.FSInputFile(path))
    os.remove(path)
