"""
Channel management — invite links, join requests, user add/remove, subscription expiry checker.
Extracted from bot.py lines 184-225, 739-755, 1011-1062.
"""

import asyncio
from datetime import datetime, timezone
from aiogram import Bot
from aiogram.types import ChatJoinRequest

from src.core.bot import bot, router
from src.utils import config
from src.utils.logger import get_logger
from src.database.connection import conn, cursor

logger = get_logger(__name__)


async def add_user_to_channel(user_id: int):
    """Directly add a user to the private channel."""
    try:
        await bot.add_chat_members(config.CHANNEL_ID, user_id)
    except Exception as e:
        logger.error(f"Failed to add user {user_id} to channel: {e}")


async def generate_unique_invite_link(user_id: int) -> str:
    """Create a join-request invite link tied to a specific user and save its hash."""
    try:
        # Create a join-request style link
        invite = await bot.create_chat_invite_link(
            chat_id=config.CHANNEL_ID,
            creates_join_request=True,
            expire_date=None,        # 🚨 ensures it's non-expiring
            member_limit=0,          # 🚨 unlimited joins (required with expire_date=None)
            name=f"Invite for {user_id}",  # Optional: helps identify in Telegram UI
        )
        logger.debug(f"Invite full data: {invite}")
        full_link = invite.invite_link
        invite_hash = full_link.split("/")[-1]  # Extract only the last part

        # Save invite hash instead of full link
        cursor.execute(
            "UPDATE users SET invite_hash = ? WHERE user_id = ?",
            (invite_hash, user_id)
        )
        conn.commit()

        logger.info(f"Generated join-request link for {user_id}: {full_link}")
        return full_link
    except Exception as e:
        logger.error(f"Failed to create join-request link for {user_id}: {e}")
        return None


async def remove_user_from_channel(user_id: int):
    """Remove a user from the channel via ban + immediate unban."""
    try:
        await bot.ban_chat_member(config.CHANNEL_ID, user_id)
        await bot.unban_chat_member(config.CHANNEL_ID, user_id)
    except Exception as e:
        logger.error(f"Failed to remove user {user_id} from channel: {e}")


@router.chat_join_request()
async def handle_join_request(event: ChatJoinRequest, bot: Bot):
    """Approve or deny channel join requests based on invite hash ownership."""
    user_id = event.from_user.id

    # Fetch the expected user ID from DB for this invite hash
    invite_hash = event.invite_link.invite_link.split("/")[-1]

    cursor.execute("SELECT user_id FROM users WHERE invite_hash = ?", (invite_hash,))
    row = cursor.fetchone()
    allowed_user_id = row[0] if row else None

    if allowed_user_id == user_id:
        await bot.approve_chat_join_request(chat_id=event.chat.id, user_id=user_id)
        logger.info(f"✅ Approved {user_id} via correct invite")
    else:
        await bot.decline_chat_join_request(chat_id=event.chat.id, user_id=user_id)
        logger.warning(f"❌ Denied {user_id}: used invalid or expired invite")


async def subscription_checker():
    """Periodic task — checks expired subscriptions, revokes invites, and kicks users daily."""
    while True:
        now = datetime.now(timezone.utc)
        cursor.execute("""
            SELECT user_id, subscription_expiry, invite_hash
            FROM users
            WHERE subscription_expiry IS NOT NULL
        """)
        users = cursor.fetchall()

        for user_id, expiry_str, invite_hash in users:
            expiry = datetime.fromisoformat(expiry_str)
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)

            days_left = (expiry - now).days

            if days_left < 0:
                # 1️⃣ Revoke their personal invite link if it exists
                if invite_hash:
                    try:
                        await bot.revoke_chat_invite_link(
                            chat_id=config.CHANNEL_ID,
                            invite_link=f"https://t.me/+{invite_hash}"
                        )
                        logger.info(f"Revoked invite link for expired user {user_id}")
                    except Exception as e:
                        logger.error(f"Failed to revoke invite for {user_id}: {e}")

                # 2️⃣ Remove user and clear their subscription & invite_hash
                await remove_user_from_channel(user_id)
                cursor.execute("""
                    UPDATE users
                       SET subscription_plan   = NULL,
                           subscription_expiry = NULL,
                           invite_hash         = NULL
                     WHERE user_id = ?
                """, (user_id,))
                conn.commit()

            elif days_left in [3, 2, 1]:
                # send reminder
                try:
                    await bot.send_message(
                        user_id,
                        f"🔔 Your subscription expires in {days_left} day(s). Please renew to keep access."
                    )
                except Exception as e:
                    logger.error(f"Failed to send reminder to {user_id}: {e}")

        # check once a day
        await asyncio.sleep(24 * 3600)
