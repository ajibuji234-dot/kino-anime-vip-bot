from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import aiosqlite

from config import DEFAULT_VIP_PLANS


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def format_sum(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " so'm"


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    async def init(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA journal_mode=WAL;")
            await db.execute("PRAGMA foreign_keys=ON;")

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    vip_until TEXT,
                    is_banned INTEGER DEFAULT 0,
                    joined_at TEXT NOT NULL,
                    last_active TEXT NOT NULL
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS admins (
                    user_id INTEGER PRIMARY KEY,
                    added_by INTEGER,
                    added_at TEXT NOT NULL
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS channels (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    invite_link TEXT NOT NULL,
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS media (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    genre TEXT DEFAULT '',
                    year TEXT DEFAULT '',
                    poster_file_id TEXT DEFAULT '',
                    views INTEGER DEFAULT 0,
                    created_by INTEGER,
                    created_at TEXT NOT NULL
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    media_id INTEGER NOT NULL,
                    episode_number INTEGER NOT NULL,
                    title TEXT DEFAULT '',
                    video_file_id TEXT NOT NULL,
                    duration INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (media_id) REFERENCES media(id) ON DELETE CASCADE,
                    UNIQUE (media_id, episode_number)
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS favorites (
                    user_id INTEGER NOT NULL,
                    media_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, media_id),
                    FOREIGN KEY (media_id) REFERENCES media(id) ON DELETE CASCADE
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS reactions (
                    user_id INTEGER NOT NULL,
                    media_id INTEGER NOT NULL,
                    value INTEGER NOT NULL,
                    PRIMARY KEY (user_id, media_id),
                    FOREIGN KEY (media_id) REFERENCES media(id) ON DELETE CASCADE
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS vip_plans (
                    plan_key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    days INTEGER NOT NULL,
                    price_uzs INTEGER NOT NULL
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS vip_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    plan_key TEXT NOT NULL,
                    days INTEGER NOT NULL,
                    amount_uzs INTEGER NOT NULL,
                    receipt_file_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    reviewed_by INTEGER,
                    created_at TEXT NOT NULL,
                    reviewed_at TEXT
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS promo_codes (
                    code TEXT PRIMARY KEY COLLATE NOCASE,
                    days INTEGER NOT NULL,
                    max_uses INTEGER NOT NULL,
                    used_count INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS promo_redemptions (
                    code TEXT NOT NULL COLLATE NOCASE,
                    user_id INTEGER NOT NULL,
                    redeemed_at TEXT NOT NULL,
                    PRIMARY KEY (code, user_id)
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )

            # Seed default VIP plans
            for key, name, days, price in DEFAULT_VIP_PLANS:
                await db.execute(
                    """
                    INSERT OR IGNORE INTO vip_plans (plan_key, name, days, price_uzs)
                    VALUES (?, ?, ?, ?)
                    """,
                    (key, name, days, price),
                )

            # Seed default settings
            defaults = {
                "mandatory_sub_enabled": "1",
                "payment_card": "8600 0000 0000 0000 (Admin tomonidan kiritilmagan)",
                "payment_owner": "Bot Egasi",
                "support_username": "",
                "protect_18plus": "1",
                "owner_id": "0",
            }
            for k, v in defaults.items():
                await db.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (k, v),
                )

            await db.commit()

    # ---------- Settings ----------
    async def get_setting(self, key: str, default: str = "") -> str:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = await cur.fetchone()
            return row[0] if row else default

    async def set_setting(self, key: str, value: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            await db.commit()

    # ---------- Users & Admins ----------
    async def upsert_user(self, user_id: int, username: Optional[str], full_name: str) -> bool:
        """Creates or updates user. Returns True if newly created."""
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
            exists = await cur.fetchone() is not None
            if exists:
                await db.execute(
                    "UPDATE users SET username = ?, full_name = ?, last_active = ? WHERE user_id = ?",
                    (username or "", full_name, now, user_id),
                )
            else:
                await db.execute(
                    """
                    INSERT INTO users (user_id, username, full_name, vip_until, is_banned, joined_at, last_active)
                    VALUES (?, ?, ?, NULL, 0, ?, ?)
                    """,
                    (user_id, username or "", full_name, now, now),
                )
            await db.commit()
            return not exists

    async def get_user(self, user_id: int) -> Optional[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def find_user_by_identifier(self, identifier: str) -> Optional[dict[str, Any]]:
        ident = identifier.strip()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if ident.lstrip("-").isdigit():
                cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (int(ident),))
                row = await cur.fetchone()
                if row:
                    return dict(row)
            uname = ident.lstrip("@").lower()
            if uname:
                cur = await db.execute(
                    "SELECT * FROM users WHERE LOWER(username) = ?", (uname,)
                )
                row = await cur.fetchone()
                if row:
                    return dict(row)
        return None

    async def get_all_user_ids(self, filter_mode: str = "all") -> list[int]:
        now_iso = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            if filter_mode == "vip":
                cur = await db.execute(
                    "SELECT user_id FROM users WHERE is_banned = 0 AND vip_until IS NOT NULL AND vip_until > ?",
                    (now_iso,),
                )
            elif filter_mode == "non_vip":
                cur = await db.execute(
                    "SELECT user_id FROM users WHERE is_banned = 0 AND (vip_until IS NULL OR vip_until <= ?)",
                    (now_iso,),
                )
            else:
                cur = await db.execute("SELECT user_id FROM users WHERE is_banned = 0")
            rows = await cur.fetchall()
            return [r[0] for r in rows]

    async def get_admins(self) -> list[int]:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("SELECT user_id FROM admins")
            rows = await cur.fetchall()
            return [r[0] for r in rows]

    async def add_admin(self, user_id: int, added_by: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR IGNORE INTO admins (user_id, added_by, added_at) VALUES (?, ?, ?)",
                (user_id, added_by, utc_now_iso()),
            )
            await db.commit()

    async def remove_admin(self, user_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM admins WHERE user_id = ?", (user_id,))
            await db.commit()

    # ---------- VIP ----------
    async def is_user_vip(self, user_id: int) -> bool:
        user = await self.get_user(user_id)
        if not user:
            return False
        vip_until = parse_iso(user.get("vip_until"))
        return vip_until is not None and vip_until > utc_now()

    async def grant_vip(self, user_id: int, days: int, username: str = "", full_name: str = "") -> datetime:
        now = utc_now()
        user = await self.get_user(user_id)
        if not user:
            await self.upsert_user(user_id, username, full_name or f"User {user_id}")
            base = now
        else:
            existing = parse_iso(user.get("vip_until"))
            base = existing if (existing and existing > now) else now

        new_until = base + timedelta(days=days)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET vip_until = ? WHERE user_id = ?",
                (new_until.isoformat(), user_id),
            )
            await db.commit()
        return new_until

    async def revoke_vip(self, user_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE users SET vip_until = NULL WHERE user_id = ?", (user_id,))
            await db.commit()

    async def get_vip_plans(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM vip_plans ORDER BY days ASC")
            return [dict(r) for r in await cur.fetchall()]

    async def get_vip_plan(self, plan_key: str) -> Optional[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM vip_plans WHERE plan_key = ?", (plan_key,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def update_vip_plan_price(self, plan_key: str, price_uzs: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE vip_plans SET price_uzs = ? WHERE plan_key = ?",
                (price_uzs, plan_key),
            )
            await db.commit()

    async def create_vip_payment(
        self, user_id: int, plan_key: str, days: int, amount_uzs: int, receipt_file_id: str
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO vip_payments (user_id, plan_key, days, amount_uzs, receipt_file_id, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'pending', ?)
                """,
                (user_id, plan_key, days, amount_uzs, receipt_file_id, utc_now_iso()),
            )
            await db.commit()
            return cur.lastrowid

    async def get_vip_payment(self, payment_id: int) -> Optional[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM vip_payments WHERE id = ?", (payment_id,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def set_vip_payment_status(self, payment_id: int, status: str, reviewer_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE vip_payments SET status = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (status, reviewer_id, utc_now_iso(), payment_id),
            )
            await db.commit()

    async def get_pending_payments(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM vip_payments WHERE status = 'pending' ORDER BY id DESC"
            )
            return [dict(r) for r in await cur.fetchall()]

    # ---------- Mandatory Channels ----------
    async def list_channels(self, only_active: bool = False) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            q = "SELECT * FROM channels"
            if only_active:
                q += " WHERE is_active = 1"
            q += " ORDER BY id ASC"
            cur = await db.execute(q)
            return [dict(r) for r in await cur.fetchall()]

    async def add_channel(self, chat_id: str, title: str, invite_link: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO channels (chat_id, title, invite_link, is_active, created_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    title = excluded.title,
                    invite_link = excluded.invite_link,
                    is_active = 1
                """,
                (chat_id, title, invite_link, utc_now_iso()),
            )
            await db.commit()

    async def remove_channel(self, channel_db_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM channels WHERE id = ?", (channel_db_id,))
            await db.commit()

    # ---------- Media & Episodes ----------
    async def code_exists(self, code: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("SELECT 1 FROM media WHERE code = ?", (code.strip(),))
            return await cur.fetchone() is not None

    async def create_media(
        self,
        code: str,
        category: str,
        title: str,
        description: str,
        genre: str,
        year: str,
        poster_file_id: str,
        created_by: int,
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO media (code, category, title, description, genre, year, poster_file_id, views, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (code.strip(), category, title.strip(), description.strip(), genre.strip(), year.strip(), poster_file_id, created_by, utc_now_iso()),
            )
            await db.commit()
            return cur.lastrowid

    async def add_episode(
        self, media_id: int, video_file_id: str, title: str = "", duration: int = 0, episode_number: Optional[int] = None
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            if episode_number is None:
                cur = await db.execute(
                    "SELECT COALESCE(MAX(episode_number), 0) + 1 FROM episodes WHERE media_id = ?",
                    (media_id,),
                )
                row = await cur.fetchone()
                episode_number = int(row[0])
            ep_title = title.strip() or f"{episode_number}-qism"
            await db.execute(
                """
                INSERT INTO episodes (media_id, episode_number, title, video_file_id, duration, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (media_id, episode_number, ep_title, video_file_id, duration, utc_now_iso()),
            )
            await db.commit()
            return episode_number

    async def get_media_by_id(self, media_id: int) -> Optional[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM media WHERE id = ?", (media_id,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_media_by_code(self, code: str) -> Optional[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM media WHERE code = ?", (code.strip(),))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def list_media_by_category(
        self, category: str, page: int = 0, page_size: int = 8, sort_by: str = "newest"
    ) -> tuple[list[dict[str, Any]], int]:
        order_sql = "m.views DESC, m.id DESC" if sort_by == "views" else "m.id DESC"
        offset = page * page_size
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur_count = await db.execute(
                "SELECT COUNT(*) FROM media WHERE category = ?", (category,)
            )
            total = int((await cur_count.fetchone())[0])
            cur = await db.execute(
                f"""
                SELECT m.*, COUNT(e.id) AS episode_count
                FROM media m
                LEFT JOIN episodes e ON e.media_id = m.id
                WHERE m.category = ?
                GROUP BY m.id
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                (category, page_size, offset),
            )
            items = [dict(r) for r in await cur.fetchall()]
            return items, total

    async def list_top_or_new(
        self, include_18plus: bool, sort_by: str = "views", limit: int = 10
    ) -> list[dict[str, Any]]:
        order_sql = "m.views DESC, m.id DESC" if sort_by == "views" else "m.id DESC"
        where_sql = "" if include_18plus else "WHERE m.category NOT IN ('vip18_movie', 'vip18_anime')"
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                f"""
                SELECT m.*, COUNT(e.id) AS episode_count
                FROM media m
                LEFT JOIN episodes e ON e.media_id = m.id
                {where_sql}
                GROUP BY m.id
                ORDER BY {order_sql}
                LIMIT ?
                """,
                (limit,),
            )
            return [dict(r) for r in await cur.fetchall()]

    async def search_media(self, query: str, include_18plus: bool, limit: int = 12) -> list[dict[str, Any]]:
        q = f"%{query.strip()}%"
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if include_18plus:
                cur = await db.execute(
                    """
                    SELECT m.*, COUNT(e.id) AS episode_count
                    FROM media m
                    LEFT JOIN episodes e ON e.media_id = m.id
                    WHERE m.code LIKE ? OR m.title LIKE ? OR m.genre LIKE ?
                    GROUP BY m.id
                    ORDER BY CASE WHEN LOWER(m.code) = LOWER(?) THEN 0 ELSE 1 END, m.views DESC
                    LIMIT ?
                    """,
                    (q, q, q, query.strip(), limit),
                )
            else:
                cur = await db.execute(
                    """
                    SELECT m.*, COUNT(e.id) AS episode_count
                    FROM media m
                    LEFT JOIN episodes e ON e.media_id = m.id
                    WHERE m.category NOT IN ('vip18_movie', 'vip18_anime')
                      AND (m.code LIKE ? OR m.title LIKE ? OR m.genre LIKE ?)
                    GROUP BY m.id
                    ORDER BY CASE WHEN LOWER(m.code) = LOWER(?) THEN 0 ELSE 1 END, m.views DESC
                    LIMIT ?
                    """,
                    (q, q, q, query.strip(), limit),
                )
            return [dict(r) for r in await cur.fetchall()]

    async def get_episodes(self, media_id: int) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM episodes WHERE media_id = ? ORDER BY episode_number ASC",
                (media_id,),
            )
            return [dict(r) for r in await cur.fetchall()]

    async def get_episode(self, media_id: int, episode_number: int) -> Optional[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM episodes WHERE media_id = ? AND episode_number = ?",
                (media_id, episode_number),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def increment_views(self, media_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE media SET views = views + 1 WHERE id = ?", (media_id,))
            await db.commit()

    async def update_media_field(self, media_id: int, field: str, value: str) -> None:
        if field not in {"title", "code", "category", "description", "genre", "year"}:
            raise ValueError(f"Invalid field: {field}")
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(f"UPDATE media SET {field} = ? WHERE id = ?", (value.strip(), media_id))
            await db.commit()

    async def delete_episode(self, media_id: int, episode_number: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "DELETE FROM episodes WHERE media_id = ? AND episode_number = ?",
                (media_id, episode_number),
            )
            await db.commit()

    async def delete_media(self, media_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM media WHERE id = ?", (media_id,))
            await db.commit()

    # ---------- Favorites & Reactions ----------
    async def toggle_favorite(self, user_id: int, media_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "SELECT 1 FROM favorites WHERE user_id = ? AND media_id = ?",
                (user_id, media_id),
            )
            exists = await cur.fetchone() is not None
            if exists:
                await db.execute(
                    "DELETE FROM favorites WHERE user_id = ? AND media_id = ?",
                    (user_id, media_id),
                )
            else:
                await db.execute(
                    "INSERT INTO favorites (user_id, media_id, created_at) VALUES (?, ?, ?)",
                    (user_id, media_id, utc_now_iso()),
                )
            await db.commit()
            return not exists

    async def is_favorite(self, user_id: int, media_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "SELECT 1 FROM favorites WHERE user_id = ? AND media_id = ?",
                (user_id, media_id),
            )
            return await cur.fetchone() is not None

    async def list_favorites(self, user_id: int, include_18plus: bool) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            extra = "" if include_18plus else "AND m.category NOT IN ('vip18_movie', 'vip18_anime')"
            cur = await db.execute(
                f"""
                SELECT m.*, COUNT(e.id) AS episode_count
                FROM favorites f
                JOIN media m ON m.id = f.media_id
                LEFT JOIN episodes e ON e.media_id = m.id
                WHERE f.user_id = ? {extra}
                GROUP BY m.id
                ORDER BY f.created_at DESC
                """,
                (user_id,),
            )
            return [dict(r) for r in await cur.fetchall()]

    async def set_reaction(self, user_id: int, media_id: int, value: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "SELECT value FROM reactions WHERE user_id = ? AND media_id = ?",
                (user_id, media_id),
            )
            row = await cur.fetchone()
            if row and row[0] == value:
                await db.execute(
                    "DELETE FROM reactions WHERE user_id = ? AND media_id = ?",
                    (user_id, media_id),
                )
            else:
                await db.execute(
                    """
                    INSERT INTO reactions (user_id, media_id, value) VALUES (?, ?, ?)
                    ON CONFLICT(user_id, media_id) DO UPDATE SET value = excluded.value
                    """,
                    (user_id, media_id, value),
                )
            await db.commit()

    async def get_reaction_counts(self, media_id: int) -> tuple[int, int]:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN value = 1 THEN 1 ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN value = -1 THEN 1 ELSE 0 END), 0)
                FROM reactions WHERE media_id = ?
                """,
                (media_id,),
            )
            row = await cur.fetchone()
            return int(row[0]), int(row[1])

    # ---------- Promo Codes ----------
    async def create_promo_code(self, code: str, days: int, max_uses: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO promo_codes (code, days, max_uses, used_count, is_active, created_at)
                VALUES (?, ?, ?, 0, 1, ?)
                ON CONFLICT(code) DO UPDATE SET
                    days = excluded.days,
                    max_uses = excluded.max_uses,
                    used_count = 0,
                    is_active = 1
                """,
                (code.strip().upper(), days, max_uses, utc_now_iso()),
            )
            await db.commit()

    async def list_promo_codes(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM promo_codes ORDER BY created_at DESC LIMIT 20")
            return [dict(r) for r in await cur.fetchall()]

    async def deactivate_promo_code(self, code: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE promo_codes SET is_active = 0 WHERE code = ?", (code.strip(),))
            await db.commit()

    async def redeem_promo_code(self, user_id: int, code: str) -> tuple[bool, str, Optional[datetime]]:
        clean = code.strip().upper()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM promo_codes WHERE code = ?", (clean,))
            promo = await cur.fetchone()
            if not promo or not promo["is_active"]:
                return False, "❌ Bunday faol promokod topilmadi.", None
            if promo["used_count"] >= promo["max_uses"]:
                return False, "❌ Bu promokodning foydalanish limiti tugagan.", None

            cur2 = await db.execute(
                "SELECT 1 FROM promo_redemptions WHERE code = ? AND user_id = ?",
                (clean, user_id),
            )
            if await cur2.fetchone():
                return False, "⚠️ Siz bu promokoddan allaqachon foydalangansiz.", None

            days = int(promo["days"])
            await db.execute(
                "INSERT INTO promo_redemptions (code, user_id, redeemed_at) VALUES (?, ?, ?)",
                (clean, user_id, utc_now_iso()),
            )
            await db.execute(
                "UPDATE promo_codes SET used_count = used_count + 1 WHERE code = ?",
                (clean,),
            )
            await db.commit()

        until = await self.grant_vip(user_id, days)
        return True, f"🎉 Tabriklaymiz! Promokod faollashtirildi: +{days} kun VIP!", until

    # ---------- Stats ----------
    async def get_stats(self) -> dict[str, Any]:
        now = utc_now()
        today_prefix = now.strftime("%Y-%m-%d")
        now_iso = now.isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            total_users = (await (await db.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
            active_vips = (
                await (
                    await db.execute(
                        "SELECT COUNT(*) FROM users WHERE vip_until IS NOT NULL AND vip_until > ?",
                        (now_iso,),
                    )
                ).fetchone()
            )[0]
            today_users = (
                await (
                    await db.execute(
                        "SELECT COUNT(*) FROM users WHERE joined_at LIKE ?",
                        (f"{today_prefix}%",),
                    )
                ).fetchone()
            )[0]
            total_movies = (
                await (await db.execute("SELECT COUNT(*) FROM media WHERE category = 'movie'")).fetchone()
            )[0]
            total_animes = (
                await (await db.execute("SELECT COUNT(*) FROM media WHERE category = 'anime'")).fetchone()
            )[0]
            total_18_movies = (
                await (await db.execute("SELECT COUNT(*) FROM media WHERE category = 'vip18_movie'")).fetchone()
            )[0]
            total_18_animes = (
                await (await db.execute("SELECT COUNT(*) FROM media WHERE category = 'vip18_anime'")).fetchone()
            )[0]
            total_episodes = (
                await (await db.execute("SELECT COUNT(*) FROM episodes")).fetchone()
            )[0]
            total_views = (
                await (await db.execute("SELECT COALESCE(SUM(views), 0) FROM media")).fetchone()
            )[0]
            pending_payments = (
                await (
                    await db.execute("SELECT COUNT(*) FROM vip_payments WHERE status = 'pending'")
                ).fetchone()
            )[0]

        return {
            "total_users": total_users,
            "active_vips": active_vips,
            "today_users": today_users,
            "total_movies": total_movies,
            "total_animes": total_animes,
            "total_18_movies": total_18_movies,
            "total_18_animes": total_18_animes,
            "total_episodes": total_episodes,
            "total_views": total_views,
            "pending_payments": pending_payments,
        }
