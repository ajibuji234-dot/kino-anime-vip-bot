from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from typing import Any, Optional
from urllib.parse import parse_qsl

import aiohttp
from aiohttp import web
from aiogram import Bot

from config import CATEGORIES, VIP_18_CATEGORIES, Config
from database import Database, format_sum
from keyboards import admin_payment_review_keyboard, player_keyboard
from services import (
    check_mandatory_subscriptions,
    format_uz_time,
    get_notify_admin_ids,
    is_admin_or_owner,
    is_vip_or_privileged,
)

WEBAPP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webapp")


def verify_telegram_init_data(init_data: str, bot_token: str, max_age_seconds: int = 86400) -> Optional[dict[str, Any]]:
    """
    Verifies Telegram WebApp initData signature (HMAC-SHA256).
    Returns parsed user dict if valid, else None.
    """
    if not init_data or not bot_token:
        return None
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    except Exception:
        return None

    received_hash = parsed.pop("hash", None)
    if not received_hash:
        return None

    auth_date_s = parsed.get("auth_date", "0")
    if auth_date_s.isdigit():
        auth_date = int(auth_date_s)
        if max_age_seconds > 0 and (time.time() - auth_date) > max_age_seconds:
            return None

    data_check_string = "\n".join(f"{k}={parsed[k]}" for k in sorted(parsed.keys()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_hash, received_hash):
        return None

    user_raw = parsed.get("user")
    if not user_raw:
        return None
    try:
        return json.loads(user_raw)
    except Exception:
        return None


class WebAppHandler:
    def __init__(self, bot: Bot, db: Database, config: Config) -> None:
        self.bot = bot
        self.db = db
        self.config = config

    async def _auth_user(self, request: web.Request) -> Optional[dict[str, Any]]:
        init_data = request.headers.get("X-Telegram-Init-Data") or request.query.get("initData", "")
        user = verify_telegram_init_data(init_data, self.config.bot_token)
        if not user or "id" not in user:
            return None
        uid = int(user["id"])
        full_name = " ".join(
            p for p in [user.get("first_name", ""), user.get("last_name", "")] if p
        ).strip() or f"User {uid}"
        await self.db.upsert_user(uid, user.get("username"), full_name)
        return user

    async def index(self, _request: web.Request) -> web.FileResponse:
        return web.FileResponse(os.path.join(WEBAPP_DIR, "index.html"))

    async def health(self, _request: web.Request) -> web.Response:
        stats = await self.db.get_stats()
        return web.json_response({"status": "ok", "stats": stats})

    async def api_bootstrap(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Telegram auth required"}, status=401)

        uid = int(tg_user["id"])
        user_row = await self.db.get_user(uid)
        is_adm = await is_admin_or_owner(self.db, self.config, uid)
        is_vip_raw = await self.db.is_user_vip(uid)
        has_vip = await is_vip_or_privileged(self.db, self.config, uid)

        sub_ok, missing_channels = await check_mandatory_subscriptions(
            self.bot, self.db, self.config, uid
        )

        plans = await self.db.get_vip_plans()
        for p in plans:
            p["price_formatted"] = format_sum(int(p["price_uzs"]))

        card = await self.db.get_setting("payment_card", "")
        card_owner = await self.db.get_setting("payment_owner", "")
        support = await self.db.get_setting("support_username", "")

        return web.json_response(
            {
                "user": {
                    "id": uid,
                    "full_name": user_row.get("full_name", "") if user_row else "",
                    "username": user_row.get("username", "") if user_row else "",
                    "is_vip": is_vip_raw,
                    "has_vip_access": has_vip,
                    "is_admin": is_adm,
                    "vip_until": format_uz_time(user_row.get("vip_until")) if (is_vip_raw and user_row) else None,
                },
                "subscription": {
                    "ok": sub_ok,
                    "missing": [
                        {"title": c["title"], "invite_link": c["invite_link"]}
                        for c in missing_channels
                    ],
                },
                "vip_plans": plans,
                "payment": {
                    "card": card,
                    "owner": card_owner,
                    "support": support,
                },
            }
        )

    async def api_catalog(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Unauthorized"}, status=401)
        uid = int(tg_user["id"])

        sub_ok, missing = await check_mandatory_subscriptions(self.bot, self.db, self.config, uid)
        if not sub_ok:
            return web.json_response({"error": "subscription_required", "missing": missing}, status=403)

        category = request.query.get("category", "movie")
        search_q = request.query.get("q", "").strip()
        sort_by = request.query.get("sort", "newest")
        has_vip = await is_vip_or_privileged(self.db, self.config, uid)

        if search_q:
            items = await self.db.search_media(search_q, include_18plus=has_vip, limit=40)
            return web.json_response({"items": items, "locked": False})

        if category == "favorites":
            items = await self.db.list_favorites(uid, include_18plus=has_vip)
            return web.json_response({"items": items, "locked": False})

        if category == "top":
            items = await self.db.list_top_or_new(include_18plus=has_vip, sort_by="views", limit=25)
            return web.json_response({"items": items, "locked": False})

        if category in VIP_18_CATEGORIES and not has_vip:
            return web.json_response({"items": [], "locked": True})

        items, total = await self.db.list_media_by_category(
            category, page=0, page_size=100, sort_by=sort_by
        )
        return web.json_response({"items": items, "total": total, "locked": False})

    async def api_media_detail(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Unauthorized"}, status=401)
        uid = int(tg_user["id"])

        sub_ok, _ = await check_mandatory_subscriptions(self.bot, self.db, self.config, uid)
        if not sub_ok:
            return web.json_response({"error": "subscription_required"}, status=403)

        media_id = int(request.match_info["media_id"])
        media = await self.db.get_media_by_id(media_id)
        if not media:
            return web.json_response({"error": "Not found"}, status=404)

        has_vip = await is_vip_or_privileged(self.db, self.config, uid)
        if media["category"] in VIP_18_CATEGORIES and not has_vip:
            return web.json_response({"error": "vip_required"}, status=403)

        await self.db.increment_views(media_id)
        media["views"] = int(media.get("views", 0)) + 1
        episodes = await self.db.get_episodes(media_id)
        is_fav = await self.db.is_favorite(uid, media_id)
        likes, dislikes = await self.db.get_reaction_counts(media_id)

        return web.json_response(
            {
                "media": media,
                "category_name": CATEGORIES.get(media["category"], media["category"]),
                "episodes": episodes,
                "is_favorite": is_fav,
                "likes": likes,
                "dislikes": dislikes,
            }
        )

    async def api_toggle_favorite(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Unauthorized"}, status=401)
        media_id = int(request.match_info["media_id"])
        added = await self.db.toggle_favorite(int(tg_user["id"]), media_id)
        return web.json_response({"is_favorite": added})

    async def api_react(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Unauthorized"}, status=401)
        media_id = int(request.match_info["media_id"])
        body = await request.json()
        val = 1 if int(body.get("value", 1)) >= 0 else -1
        await self.db.set_reaction(int(tg_user["id"]), media_id, val)
        likes, dislikes = await self.db.get_reaction_counts(media_id)
        return web.json_response({"likes": likes, "dislikes": dislikes})

    async def api_send_to_chat(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Unauthorized"}, status=401)
        uid = int(tg_user["id"])

        sub_ok, _ = await check_mandatory_subscriptions(self.bot, self.db, self.config, uid)
        if not sub_ok:
            return web.json_response({"error": "subscription_required"}, status=403)

        body = await request.json()
        media_id = int(body.get("media_id", 0))
        ep_num = int(body.get("episode_number", 1))
        media = await self.db.get_media_by_id(media_id)
        if not media:
            return web.json_response({"error": "Not found"}, status=404)

        has_vip = await is_vip_or_privileged(self.db, self.config, uid)
        if media["category"] in VIP_18_CATEGORIES and not has_vip:
            return web.json_response({"error": "vip_required"}, status=403)

        episodes = await self.db.get_episodes(media_id)
        ep = next((e for e in episodes if e["episode_number"] == ep_num), None)
        if not ep:
            return web.json_response({"error": "Episode not found"}, status=404)

        is_fav = await self.db.is_favorite(uid, media_id)
        likes, dislikes = await self.db.get_reaction_counts(media_id)
        kb = player_keyboard(media, episodes, ep_num, is_fav, likes, dislikes)
        protect_18 = await self.db.get_setting("protect_18plus", "1")
        protect = (media["category"] in VIP_18_CATEGORIES) and (protect_18 == "1")

        ep_label = ep.get("title") or f"{ep_num}-qism"
        caption = f"🎬 <b>{media['title']}</b>\n🎞 {ep_label} ({ep_num}/{len(episodes)}) • 🔑 <code>{media['code']}</code>"
        await self.bot.send_video(
            chat_id=uid,
            video=ep["video_file_id"],
            caption=caption,
            reply_markup=kb,
            protect_content=protect,
            parse_mode="HTML",
        )
        return web.json_response({"ok": True})

    async def api_file_proxy(self, request: web.Request) -> web.StreamResponse:
        """Proxies Telegram poster/video files <= 20MB safely with Range support."""
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Unauthorized"}, status=401)
        uid = int(tg_user["id"])

        kind = request.match_info["kind"]
        media_id = int(request.match_info["media_id"])
        media = await self.db.get_media_by_id(media_id)
        if not media:
            return web.Response(status=404, text="Not found")

        has_vip = await is_vip_or_privileged(self.db, self.config, uid)
        if media["category"] in VIP_18_CATEGORIES and not has_vip:
            return web.Response(status=403, text="VIP required")

        if kind == "poster":
            file_id = media.get("poster_file_id", "")
            default_ct = "image/jpeg"
        else:
            ep_num = int(request.query.get("ep", "1"))
            ep = await self.db.get_episode(media_id, ep_num)
            if not ep:
                return web.Response(status=404, text="Episode not found")
            file_id = ep["video_file_id"]
            default_ct = "video/mp4"

        if not file_id:
            return web.Response(status=404, text="No file")

        try:
            tg_file = await self.bot.get_file(file_id)
        except Exception:
            return web.json_response(
                {"error": "file_too_big", "message": "Video 20MB dan katta — Telegram chatga yuborib ko'ring."},
                status=413,
            )

        url = f"https://api.telegram.org/file/bot{self.config.bot_token}/{tg_file.file_path}"
        fwd_headers = {}
        if "Range" in request.headers:
            fwd_headers["Range"] = request.headers["Range"]

        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=fwd_headers) as upstream:
                resp = web.StreamResponse(status=upstream.status)
                for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                    if h in upstream.headers:
                        resp.headers[h] = upstream.headers[h]
                if "Content-Type" not in resp.headers:
                    resp.headers["Content-Type"] = default_ct
                resp.headers["Accept-Ranges"] = "bytes"
                await resp.prepare(request)
                async for chunk in upstream.content.iter_chunked(65536):
                    await resp.write(chunk)
                await resp.write_eof()
                return resp

    async def api_redeem_promo(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Unauthorized"}, status=401)
        body = await request.json()
        code = str(body.get("code", "")).strip()
        ok, msg, until = await self.db.redeem_promo_code(int(tg_user["id"]), code)
        return web.json_response(
            {
                "ok": ok,
                "message": msg,
                "vip_until": format_uz_time(until) if until else None,
            }
        )

    async def api_upload_receipt(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user:
            return web.json_response({"error": "Unauthorized"}, status=401)
        uid = int(tg_user["id"])

        reader = await request.multipart()
        plan_key = "month1"
        file_bytes = b""
        filename = "receipt.jpg"

        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name == "plan_key":
                plan_key = (await part.text()).strip()
            elif part.name == "receipt":
                filename = part.filename or "receipt.jpg"
                file_bytes = await part.read(decode=False)

        if not file_bytes:
            return web.json_response({"error": "Chek fayli yuklanmadi"}, status=400)

        plan = await self.db.get_vip_plan(plan_key)
        if not plan:
            return web.json_response({"error": "Tarif topilmadi"}, status=404)

        from aiogram.types import BufferedInputFile

        doc = BufferedInputFile(file_bytes, filename=filename)
        uname = f"@{tg_user.get('username')}" if tg_user.get("username") else "yo'q"
        full_name = tg_user.get("first_name", "")

        # Send to first notify admin or owner to obtain a persistent file_id, or send to all admins
        admin_ids = await get_notify_admin_ids(self.db, self.config)
        stored_file_id = ""
        payment_id = await self.db.create_vip_payment(
            user_id=uid,
            plan_key=plan_key,
            days=int(plan["days"]),
            amount_uzs=int(plan["price_uzs"]),
            receipt_file_id="webapp_upload",
        )
        caption = (
            f"💳 <b>Mini App orqali VIP to'lov #{payment_id}</b>\n\n"
            f"👤 {full_name} ({uname})\n"
            f"🆔 ID: <code>{uid}</code>\n"
            f"📦 Tarif: <b>{plan['name']}</b> ({plan['days']} kun)\n"
            f"💰 Summa: <b>{format_sum(int(plan['price_uzs']))}</b>"
        )
        for aid in admin_ids:
            try:
                sent = await self.bot.send_photo(
                    aid,
                    photo=doc,
                    caption=caption,
                    reply_markup=admin_payment_review_keyboard(payment_id),
                    parse_mode="HTML",
                )
                if sent.photo:
                    stored_file_id = sent.photo[-1].file_id
            except Exception:
                try:
                    sent = await self.bot.send_document(
                        aid,
                        document=BufferedInputFile(file_bytes, filename=filename),
                        caption=caption,
                        reply_markup=admin_payment_review_keyboard(payment_id),
                        parse_mode="HTML",
                    )
                    if sent.document:
                        stored_file_id = sent.document.file_id
                except Exception:
                    pass

        if stored_file_id:
            # Update receipt_file_id if captured
            import aiosqlite

            async with aiosqlite.connect(self.db.db_path) as conn:
                await conn.execute(
                    "UPDATE vip_payments SET receipt_file_id = ? WHERE id = ?",
                    (stored_file_id, payment_id),
                )
                await conn.commit()

        return web.json_response({"ok": True, "payment_id": payment_id})

    # ---------- Admin Endpoints inside WebApp ----------
    async def api_admin_overview(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user or not await is_admin_or_owner(self.db, self.config, int(tg_user["id"])):
            return web.json_response({"error": "Forbidden"}, status=403)
        stats = await self.db.get_stats()
        plans = await self.db.get_vip_plans()
        pending = await self.db.get_pending_payments()
        channels = await self.db.list_channels()
        return web.json_response(
            {
                "stats": stats,
                "plans": plans,
                "pending_payments": pending,
                "channels": channels,
                "mandatory_sub_enabled": (await self.db.get_setting("mandatory_sub_enabled", "1")) == "1",
                "payment_card": await self.db.get_setting("payment_card", ""),
                "payment_owner": await self.db.get_setting("payment_owner", ""),
            }
        )

    async def api_admin_action(self, request: web.Request) -> web.Response:
        tg_user = await self._auth_user(request)
        if not tg_user or not await is_admin_or_owner(self.db, self.config, int(tg_user["id"])):
            return web.json_response({"error": "Forbidden"}, status=403)
        admin_id = int(tg_user["id"])
        body = await request.json()
        action = body.get("action", "")

        if action == "update_vip_price":
            await self.db.update_vip_plan_price(body["plan_key"], int(body["price_uzs"]))
            return web.json_response({"ok": True})

        if action == "update_card":
            await self.db.set_setting("payment_card", str(body.get("card", "")).strip())
            await self.db.set_setting("payment_owner", str(body.get("owner", "")).strip())
            return web.json_response({"ok": True})

        if action == "gift_vip":
            ident = str(body.get("identifier", "")).strip()
            days = int(body.get("days", 7))
            found = await self.db.find_user_by_identifier(ident)
            target_id = int(found["user_id"]) if found else (int(ident) if ident.lstrip("-").isdigit() else 0)
            if target_id == 0:
                return web.json_response({"error": "Foydalanuvchi topilmadi"}, status=404)
            until = await self.db.grant_vip(target_id, days)
            try:
                await self.bot.send_message(
                    target_id,
                    f"🎁 <b>Tabriklaymiz!</b>\nBot egasi sizga <b>{days} kunlik VIP</b> sovg'a qildi!\n⏳ Muddat: <b>{format_uz_time(until)}</b> gacha.",
                    parse_mode="HTML",
                )
            except Exception:
                pass
            return web.json_response({"ok": True, "vip_until": format_uz_time(until)})

        if action == "review_payment":
            pid = int(body["payment_id"])
            approve = bool(body.get("approve"))
            pay = await self.db.get_vip_payment(pid)
            if not pay or pay["status"] != "pending":
                return web.json_response({"error": "To'lov topilmadi"}, status=404)
            if approve:
                await self.db.set_vip_payment_status(pid, "approved", admin_id)
                until = await self.db.grant_vip(pay["user_id"], int(pay["days"]))
                try:
                    await self.bot.send_message(
                        pay["user_id"],
                        f"🎉 <b>To'lovingiz tasdiqlandi!</b>\n👑 {pay['days']} kunlik VIP faollashtirildi (gacha: {format_uz_time(until)}).",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
            else:
                await self.db.set_vip_payment_status(pid, "rejected", admin_id)
                try:
                    await self.bot.send_message(
                        pay["user_id"],
                        "❌ To'lov chekingiz rad etildi.",
                    )
                except Exception:
                    pass
            return web.json_response({"ok": True})

        if action == "toggle_mandatory":
            cur = await self.db.get_setting("mandatory_sub_enabled", "1")
            await self.db.set_setting("mandatory_sub_enabled", "0" if cur == "1" else "1")
            return web.json_response({"ok": True})

        return web.json_response({"error": "Unknown action"}, status=400)


def register_webapp_routes(app: web.Application, bot: Bot, db: Database, config: Config) -> None:
    h = WebAppHandler(bot, db, config)
    app.router.add_get("/", h.index)
    app.router.add_get("/webapp", h.index)
    app.router.add_get("/health", h.health)
    app.router.add_get("/api/bootstrap", h.api_bootstrap)
    app.router.add_get("/api/catalog", h.api_catalog)
    app.router.add_get("/api/media/{media_id}", h.api_media_detail)
    app.router.add_post("/api/media/{media_id}/favorite", h.api_toggle_favorite)
    app.router.add_post("/api/media/{media_id}/react", h.api_react)
    app.router.add_post("/api/send_to_chat", h.api_send_to_chat)
    app.router.add_get("/api/file/{kind}/{media_id}", h.api_file_proxy)
    app.router.add_post("/api/promo", h.api_redeem_promo)
    app.router.add_post("/api/vip/receipt", h.api_upload_receipt)
    app.router.add_get("/api/admin/overview", h.api_admin_overview)
    app.router.add_post("/api/admin/action", h.api_admin_action)
