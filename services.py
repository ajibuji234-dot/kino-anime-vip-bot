from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from aiogram import Bot
from aiogram.enums import ChatMemberStatus

from config import Config
from database import Database, parse_iso, utc_now

UZ_TZ = timezone(timedelta(hours=5))


def format_uz_time(dt: datetime | str | None) -> str:
    if isinstance(dt, str):
        dt = parse_iso(dt)
    if not dt:
        return "Mavjud emas"
    return dt.astimezone(UZ_TZ).strftime("%d.%m.%Y %H:%M")


async def get_owner_id(db: Database, config: Config) -> int:
    if config.owner_id > 0:
        return config.owner_id
    raw = await db.get_setting("owner_id", "0")
    return int(raw) if raw.isdigit() else 0


async def is_admin_or_owner(db: Database, config: Config, user_id: int) -> bool:
    owner_id = await get_owner_id(db, config)
    if owner_id > 0 and user_id == owner_id:
        return True
    admins = await db.get_admins()
    return user_id in admins


async def is_owner(db: Database, config: Config, user_id: int) -> bool:
    owner_id = await get_owner_id(db, config)
    return owner_id > 0 and user_id == owner_id


async def is_vip_or_privileged(db: Database, config: Config, user_id: int) -> bool:
    if await is_admin_or_owner(db, config, user_id):
        return True
    return await db.is_user_vip(user_id)


async def check_mandatory_subscriptions(
    bot: Bot, db: Database, config: Config, user_id: int
) -> tuple[bool, list[dict[str, Any]]]:
    """
    Checks if user satisfies mandatory subscriptions.
    VIP users and admins bypass mandatory subscription completely.
    """
    if await is_vip_or_privileged(db, config, user_id):
        return True, []

    enabled = await db.get_setting("mandatory_sub_enabled", "1")
    if enabled != "1":
        return True, []

    channels = await db.list_channels(only_active=True)
    if not channels:
        return True, []

    missing: list[dict[str, Any]] = []
    allowed_statuses = {
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.CREATOR,
        ChatMemberStatus.RESTRICTED,
    }
    for ch in channels:
        chat_ref: str | int = ch["chat_id"]
        if isinstance(chat_ref, str) and chat_ref.lstrip("-").isdigit():
            chat_ref = int(chat_ref)
        try:
            member = await bot.get_chat_member(chat_id=chat_ref, user_id=user_id)
            if member.status not in allowed_statuses:
                missing.append(ch)
        except Exception:
            # If bot cannot inspect channel or user isn't in channel, treat as missing
            missing.append(ch)

    return len(missing) == 0, missing


async def get_notify_admin_ids(db: Database, config: Config) -> list[int]:
    ids: set[int] = set(await db.get_admins())
    owner_id = await get_owner_id(db, config)
    if owner_id > 0:
        ids.add(owner_id)
    return list(ids)
