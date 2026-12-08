from __future__ import annotations

import asyncio
import html
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import CATEGORIES, CATEGORY_SHORT, Config
from database import Database, format_sum
from keyboards import (
    admin_category_keyboard,
    admin_panel_keyboard,
    admin_payment_review_keyboard,
    cancel_reply_keyboard,
    finish_episodes_keyboard,
    main_menu_keyboard,
    skip_or_cancel_keyboard,
)
from services import (
    format_uz_time,
    get_owner_id,
    is_admin_or_owner,
    is_owner,
)

router = Router()


class AdminStates(StatesGroup):
    # Add media
    add_code = State()
    add_title = State()
    add_desc = State()
    add_poster = State()
    add_videos = State()

    # Add episode to existing
    ep_target_code = State()
    ep_upload_videos = State()

    # Manage media
    manage_code = State()
    edit_field_value = State()
    del_ep_number = State()

    # Mandatory channels
    ch_input = State()
    ch_invite = State()

    # VIP pricing & card
    vip_price_value = State()
    card_number = State()
    card_owner = State()

    # Gift VIP
    gift_user = State()
    gift_custom_days = State()

    # Promo code
    promo_input = State()

    # Broadcast
    broadcast_msg = State()

    # Admins & settings
    admin_add_id = State()
    support_username = State()


def esc(text: Any) -> str:
    return html.escape(str(text or ""))


async def require_admin_msg(message: Message, db: Database, config: Config) -> bool:
    if await is_admin_or_owner(db, config, message.from_user.id):
        return True
    await message.answer("⛔ Bu bo'lim faqat bot egasi va adminlar uchun.")
    return False


async def require_admin_cb(callback: CallbackQuery, db: Database, config: Config) -> bool:
    if await is_admin_or_owner(db, config, callback.from_user.id):
        return True
    await callback.answer("⛔ Ruxsat yo'q!", show_alert=True)
    return False


async def show_admin_home(
    target: Message | CallbackQuery, db: Database, config: Config
) -> None:
    owner_flag = await is_owner(db, config, target.from_user.id)
    stats = await db.get_stats()
    text = (
        "⚙️ <b>ADMIN PANEL</b>\n\n"
        f"👥 Foydalanuvchilar: <b>{stats['total_users']}</b> (VIP: <b>{stats['active_vips']}</b>)\n"
        f"🎬 Kinolar: <b>{stats['total_movies']}</b> | 🍥 Animelar: <b>{stats['total_animes']}</b>\n"
        f"🔞 18+ Kino: <b>{stats['total_18_movies']}</b> | 🔞 18+ Anime: <b>{stats['total_18_animes']}</b>\n"
        f"💳 Kutilayotgan cheklar: <b>{stats['pending_payments']}</b>\n\n"
        "Kerakli bo'limni tanlang:"
    )
    kb = admin_panel_keyboard(owner_flag)
    if isinstance(target, CallbackQuery) and target.message:
        try:
            await target.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            await target.message.answer(text, reply_markup=kb, parse_mode="HTML")
    elif isinstance(target, Message):
        await target.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(Command("admin"))
@router.message(F.text == "⚙️ Admin Panel")
async def cmd_admin(
    message: Message, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    if not await require_admin_msg(message, db, config):
        return
    await show_admin_home(message, db, config)


@router.callback_query(F.data == "adm:home")
async def cb_admin_home(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    if not await require_admin_cb(callback, db, config):
        return
    await callback.answer()
    await show_admin_home(callback, db, config)


# ---------- 1. Add Media (Movie / Anime / 18+) ----------
@router.callback_query(F.data == "adm:add_media")
async def cb_add_media(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await state.clear()
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "➕ <b>Yangi kontent qo'shish</b>\n\nQaysi bo'limga qo'shmoqchisiz?",
            reply_markup=admin_category_keyboard(),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("adm_cat:"))
async def cb_pick_category(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    category = callback.data.split(":")[1]
    await state.set_state(AdminStates.add_code)
    await state.update_data(category=category, videos=[])
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            f"📂 Tanlandi: <b>{CATEGORIES.get(category, category)}</b>\n\n"
            "🔑 Endi ushbu kino/anime uchun <b>kod</b> kiriting (masalan: <code>101</code> yoki <code>A12</code>):",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.add_code, F.text)
async def fsm_add_code(message: Message, state: FSMContext, db: Database) -> None:
    code = (message.text or "").strip()
    if len(code) > 24 or " " in code:
        await message.answer("⚠️ Kod 24 belgidan oshmasligi va bo'sh joy (probel) bo'lmasligi kerak. Qaytadan kiriting:")
        return
    if await db.code_exists(code):
        await message.answer(f"⚠️ <code>{esc(code)}</code> kodi allaqachon band! Boshqa kod kiriting:", parse_mode="HTML")
        return
    await state.update_data(code=code)
    await state.set_state(AdminStates.add_title)
    await message.answer("📝 Endi kino yoki anime <b>nomini</b> kiriting:", parse_mode="HTML")


@router.message(AdminStates.add_title, F.text)
async def fsm_add_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("⚠️ Nom bo'sh bo'lmasin. Qaytadan kiriting:")
        return
    await state.update_data(title=title)
    await state.set_state(AdminStates.add_desc)
    await message.answer(
        "📋 Tavsif, janr yoki yil haqida ma'lumot yozing (yoki o'tkazib yuboring):",
        reply_markup=skip_or_cancel_keyboard("adm:skip_desc"),
    )


@router.callback_query(AdminStates.add_desc, F.data == "adm:skip_desc")
async def cb_skip_desc(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(description="")
    await state.set_state(AdminStates.add_poster)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "🖼 Muqova (poster) rasmini yuboring (yoki o'tkazib yuboring):",
            reply_markup=skip_or_cancel_keyboard("adm:skip_poster"),
        )


@router.message(AdminStates.add_desc, F.text)
async def fsm_add_desc(message: Message, state: FSMContext) -> None:
    await state.update_data(description=(message.text or "").strip())
    await state.set_state(AdminStates.add_poster)
    await message.answer(
        "🖼 Muqova (poster) rasmini yuboring (yoki o'tkazib yuboring):",
        reply_markup=skip_or_cancel_keyboard("adm:skip_poster"),
    )


@router.callback_query(AdminStates.add_poster, F.data == "adm:skip_poster")
async def cb_skip_poster(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(poster_file_id="")
    await state.set_state(AdminStates.add_videos)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "🎬 Endi <b>video fayl(lar)ni</b> yuboring!\n\n"
            "• Bitta kino bo'lsa — 1 ta video yuboring.\n"
            "• Ko'p qismli anime/serial bo'lsa — qismlarni ketma-ket (1-qism, 2-qism...) yuboring.\n"
            "• Tugatgach <b>✅ Saqlash va tugatish</b> tugmasini bosing:",
            reply_markup=finish_episodes_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.add_poster, F.photo)
async def fsm_add_poster(message: Message, state: FSMContext) -> None:
    await state.update_data(poster_file_id=message.photo[-1].file_id)
    await state.set_state(AdminStates.add_videos)
    await message.answer(
        "🎬 Endi <b>video fayl(lar)ni</b> yuboring!\n\n"
        "• Bitta kino bo'lsa — 1 ta video yuboring.\n"
        "• Ko'p qismli anime/serial bo'lsa — qismlarni ketma-ket (1-qism, 2-qism...) yuboring.\n"
        "• Tugatgach <b>✅ Saqlash va tugatish</b> tugmasini bosing:",
        reply_markup=finish_episodes_keyboard(),
        parse_mode="HTML",
    )


@router.message(AdminStates.add_poster)
async def fsm_add_poster_invalid(message: Message) -> None:
    await message.answer("⚠️ Rasm yuboring yoki ⏭ O'tkazib yuborish tugmasini bosing.")


@router.message(AdminStates.add_videos, F.video)
async def fsm_receive_video(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    videos: list[dict[str, Any]] = data.get("videos", [])
    ep_num = len(videos) + 1
    ep_title = (message.caption or "").strip() or f"{ep_num}-qism"
    videos.append(
        {
            "file_id": message.video.file_id,
            "duration": message.video.duration or 0,
            "title": ep_title,
        }
    )
    await state.update_data(videos=videos)
    await message.answer(
        f"✅ <b>{ep_num}-qism</b> qo'shildi! Yana qism yuborishingiz yoki saqlashingiz mumkin:",
        reply_markup=finish_episodes_keyboard(),
        parse_mode="HTML",
    )


@router.message(AdminStates.add_videos)
async def fsm_receive_video_invalid(message: Message) -> None:
    await message.answer("⚠️ Iltimos, Telegram video fayl yuboring (Fayl/Document emas, Video sifatida).")


@router.callback_query(AdminStates.add_videos, F.data == "adm:finish_ep")
async def cb_finish_add_media(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    data = await state.get_data()
    videos: list[dict[str, Any]] = data.get("videos", [])
    if not videos:
        await callback.answer("❌ Kamida 1 ta video yuboring!", show_alert=True)
        return

    media_id = await db.create_media(
        code=data["code"],
        category=data["category"],
        title=data["title"],
        description=data.get("description", ""),
        genre="",
        year="",
        poster_file_id=data.get("poster_file_id", ""),
        created_by=callback.from_user.id,
    )
    for idx, v in enumerate(videos, start=1):
        await db.add_episode(
            media_id=media_id,
            video_file_id=v["file_id"],
            title=v["title"],
            duration=v["duration"],
            episode_number=idx,
        )

    await state.clear()
    await callback.answer("✅ Saqlandi!", show_alert=True)
    if callback.message:
        await callback.message.answer(
            "🎉 <b>Kontent muvaffaqiyatli qo'shildi!</b>\n\n"
            f"🎬 Nomi: <b>{esc(data['title'])}</b>\n"
            f"🏷 Bo'lim: {CATEGORIES.get(data['category'], data['category'])}\n"
            f"🔑 Kod: <code>{esc(data['code'])}</code>\n"
            f"📼 Qismlar: <b>{len(videos)} ta</b>",
            reply_markup=main_menu_keyboard(True),
            parse_mode="HTML",
        )


# ---------- 2. Add Episodes to Existing Code ----------
@router.callback_query(F.data == "adm:add_ep")
async def cb_add_ep_start(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await state.set_state(AdminStates.ep_target_code)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "📼 <b>Mavjud kino/animega qism qo'shish</b>\n\nKino yoki anime <b>kodini</b> kiriting:",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.ep_target_code, F.text)
async def fsm_ep_target_code(message: Message, state: FSMContext, db: Database) -> None:
    media = await db.get_media_by_code((message.text or "").strip())
    if not media:
        await message.answer("❌ Bunday kodli kino/anime topilmadi. Qaytadan kiriting:")
        return
    eps = await db.get_episodes(media["id"])
    await state.update_data(target_media_id=media["id"], added_count=0)
    await state.set_state(AdminStates.ep_upload_videos)
    await message.answer(
        f"🎬 Topildi: <b>{esc(media['title'])}</b> (Hozir {len(eps)} ta qism bor)\n\n"
        "Endi yangi qism video(lar)ini yuboring. Tugatgach <b>✅ Saqlash va tugatish</b> ni bosing:",
        reply_markup=finish_episodes_keyboard(),
        parse_mode="HTML",
    )


@router.message(AdminStates.ep_upload_videos, F.video)
async def fsm_ep_upload_video(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    media_id = int(data["target_media_id"])
    ep_num = await db.add_episode(
        media_id=media_id,
        video_file_id=message.video.file_id,
        title=(message.caption or "").strip(),
        duration=message.video.duration or 0,
    )
    added = int(data.get("added_count", 0)) + 1
    await state.update_data(added_count=added)
    await message.answer(
        f"✅ <b>{ep_num}-qism</b> qo'shildi! Yana yuborishingiz yoki tugatishingiz mumkin:",
        reply_markup=finish_episodes_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(AdminStates.ep_upload_videos, F.data == "adm:finish_ep")
async def cb_ep_upload_finish(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    data = await state.get_data()
    added = int(data.get("added_count", 0))
    await state.clear()
    await callback.answer("✅ Tugatildi!")
    if callback.message:
        await callback.message.answer(
            f"✅ Jami <b>{added} ta</b> yangi qism qo'shildi!",
            reply_markup=main_menu_keyboard(True),
            parse_mode="HTML",
        )


# ---------- 3. Manage / Edit / Delete Media ----------
@router.callback_query(F.data == "adm:manage_media")
async def cb_manage_media(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await state.set_state(AdminStates.manage_code)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "✏️ <b>Tahrirlash / O'chirish</b>\n\nKino yoki anime <b>kodini</b> kiriting:",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


def _manage_media_kb(media_id: int) -> Any:
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text="✏️ Nomi", callback_data=f"medit:title:{media_id}"),
        InlineKeyboardButton(text="🔑 Kodi", callback_data=f"medit:code:{media_id}"),
    )
    b.row(
        InlineKeyboardButton(text="📝 Tavsif", callback_data=f"medit:description:{media_id}"),
        InlineKeyboardButton(text="🗑 Qism o'chirish", callback_data=f"mdel_ep:{media_id}"),
    )
    b.row(
        InlineKeyboardButton(text="❌ To'liq o'chirish", callback_data=f"mdel_all:{media_id}"),
    )
    b.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="adm:home"))
    return b.as_markup()


@router.message(AdminStates.manage_code, F.text)
async def fsm_manage_code(message: Message, state: FSMContext, db: Database) -> None:
    media = await db.get_media_by_code((message.text or "").strip())
    if not media:
        await message.answer("❌ Bunday kodli kontent topilmadi. Qaytadan kiriting:")
        return
    await state.clear()
    eps = await db.get_episodes(media["id"])
    await message.answer(
        f"🎬 <b>{esc(media['title'])}</b>\n"
        f"🔑 Kod: <code>{esc(media['code'])}</code>\n"
        f"🏷 Bo'lim: {CATEGORIES.get(media['category'], media['category'])}\n"
        f"📼 Qismlar: {len(eps)} ta",
        reply_markup=_manage_media_kb(media["id"]),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("medit:"))
async def cb_medit_field(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    _, field, media_id_s = callback.data.split(":")
    await state.set_state(AdminStates.edit_field_value)
    await state.update_data(edit_field=field, edit_media_id=int(media_id_s))
    await callback.answer()
    labels = {"title": "yangi nomini", "code": "yangi kodini", "description": "yangi tavsifini"}
    if callback.message:
        await callback.message.answer(
            f"✏️ Kontentning <b>{labels.get(field, field)}</b> kiriting:",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.edit_field_value, F.text)
async def fsm_edit_field_value(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    field = data["edit_field"]
    media_id = int(data["edit_media_id"])
    val = (message.text or "").strip()
    if field == "code" and (await db.code_exists(val)):
        await message.answer("⚠️ Bu kod band! Boshqa kod kiriting:")
        return
    await db.update_media_field(media_id, field, val)
    await state.clear()
    await message.answer("✅ Muvaffaqiyatli yangilandi!", reply_markup=main_menu_keyboard(True))


@router.callback_query(F.data.startswith("mdel_ep:"))
async def cb_mdel_ep(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    media_id = int(callback.data.split(":")[1])
    await state.set_state(AdminStates.del_ep_number)
    await state.update_data(del_media_id=media_id)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "🗑 O'chirmoqchi bo'lgan <b>qism raqamini</b> kiriting (masalan: <code>3</code>):",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.del_ep_number, F.text)
async def fsm_del_ep_num(message: Message, state: FSMContext, db: Database) -> None:
    txt = (message.text or "").strip()
    if not txt.isdigit():
        await message.answer("⚠️ Faqat raqam kiriting:")
        return
    data = await state.get_data()
    await db.delete_episode(int(data["del_media_id"]), int(txt))
    await state.clear()
    await message.answer(f"🗑 {txt}-qism o'chirildi!", reply_markup=main_menu_keyboard(True))


@router.callback_query(F.data.startswith("mdel_all:"))
async def cb_mdel_all(
    callback: CallbackQuery, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    media_id = int(callback.data.split(":")[1])
    await db.delete_media(media_id)
    await callback.answer("🗑 Kontent o'chirildi!", show_alert=True)
    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass


# ---------- 4. Mandatory Channels ----------
async def _render_channels_menu(target: Message | CallbackQuery, db: Database) -> None:
    enabled = await db.get_setting("mandatory_sub_enabled", "1") == "1"
    channels = await db.list_channels()
    b = InlineKeyboardBuilder()
    toggle_text = "🔴 Majburiy obunani O'CHIRISH" if enabled else "🟢 Majburiy obunani YOQISH"
    b.row(InlineKeyboardButton(text=toggle_text, callback_data="ch:toggle"))
    b.row(InlineKeyboardButton(text="➕ Kanal qo'shish", callback_data="ch:add"))
    for ch in channels:
        b.row(
            InlineKeyboardButton(
                text=f"🗑 {ch['title']} ({ch['chat_id']})",
                callback_data=f"ch:del:{ch['id']}",
            )
        )
    b.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="adm:home"))

    status = "✅ YOQILGAN" if enabled else "❌ O'CHIRILGAN"
    text = (
        f"📢 <b>Majburiy obuna boshqaruvi</b>\n\n"
        f"Holat: <b>{status}</b>\n"
        f"Kanallar soni: <b>{len(channels)} ta</b>\n\n"
        "<i>⚠️ Bot kanallarni tekshira olishi uchun botni kanalga Admin qilib qo'shing!</i>\n"
        "<i>👑 VIP foydalanuvchilar obunasiz ishlaydi.</i>"
    )
    if isinstance(target, CallbackQuery) and target.message:
        try:
            await target.message.edit_text(text, reply_markup=b.as_markup(), parse_mode="HTML")
            return
        except Exception:
            await target.message.answer(text, reply_markup=b.as_markup(), parse_mode="HTML")
    elif isinstance(target, Message):
        await target.answer(text, reply_markup=b.as_markup(), parse_mode="HTML")


@router.callback_query(F.data == "adm:channels")
async def cb_adm_channels(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await callback.answer()
    await _render_channels_menu(callback, db)


@router.callback_query(F.data == "ch:toggle")
async def cb_ch_toggle(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    cur = await db.get_setting("mandatory_sub_enabled", "1")
    await db.set_setting("mandatory_sub_enabled", "0" if cur == "1" else "1")
    await callback.answer("Holat o'zgartirildi!")
    await _render_channels_menu(callback, db)


@router.callback_query(F.data.startswith("ch:del:"))
async def cb_ch_del(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    ch_id = int(callback.data.split(":")[2])
    await db.remove_channel(ch_id)
    await callback.answer("Kanal o'chirildi!")
    await _render_channels_menu(callback, db)


@router.callback_query(F.data == "ch:add")
async def cb_ch_add(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await state.set_state(AdminStates.ch_input)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "➕ <b>Kanal qo'shish</b>\n\n"
            "Kanalning <code>@username</code> sini yuboring (masalan: <code>@kanalim</code>),\n"
            "yoki yopiq kanal bo'lsa kanal ID sini (<code>-100...</code>) yuboring,\n"
            "yoki kanaldan biror postni shu yerga forward qiling:",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.ch_input)
async def fsm_ch_input(
    message: Message, state: FSMContext, bot: Bot, db: Database
) -> None:
    chat_ref: str | int = ""
    title = ""
    invite = ""

    if message.forward_from_chat:
        chat_ref = message.forward_from_chat.id
        title = message.forward_from_chat.title or str(chat_ref)
        if message.forward_from_chat.username:
            chat_ref = f"@{message.forward_from_chat.username}"
            invite = f"https://t.me/{message.forward_from_chat.username}"
    elif message.text:
        raw = message.text.strip()
        if raw.startswith("https://t.me/") and not raw.startswith("https://t.me/+"):
            uname = raw.rstrip("/").split("/")[-1]
            chat_ref = f"@{uname}"
            invite = raw
        elif raw.startswith("@"):
            chat_ref = raw
            invite = f"https://t.me/{raw.lstrip('@')}"
        elif raw.lstrip("-").isdigit():
            chat_ref = int(raw)
        else:
            await message.answer("⚠️ Noto'g'ri format. @username, -100... ID yoki forward yuboring:")
            return
    else:
        await message.answer("⚠️ @username, kanal ID yoki forward yuboring:")
        return

    try:
        chat = await bot.get_chat(chat_ref)
        title = chat.title or str(chat_ref)
        if chat.username:
            invite = f"https://t.me/{chat.username}"
            stored_id = f"@{chat.username}"
        else:
            stored_id = str(chat.id)
            invite = chat.invite_link or invite
    except Exception:
        stored_id = str(chat_ref)
        title = title or stored_id

    if not invite:
        await state.update_data(ch_id=stored_id, ch_title=title)
        await state.set_state(AdminStates.ch_invite)
        await message.answer(
            "🔗 Bu yopiq kanal ekan. Kanalga kirish havolasini (invite link: <code>https://t.me/+...</code>) yuboring:",
            parse_mode="HTML",
        )
        return

    await db.add_channel(stored_id, title, invite)
    await state.clear()
    await message.answer(
        f"✅ Kanal qo'shildi: <b>{esc(title)}</b> ({esc(stored_id)})\n"
        "<i>Eslatma: Bot ushbu kanalda Admin bo'lishi kerak!</i>",
        reply_markup=main_menu_keyboard(True),
        parse_mode="HTML",
    )


@router.message(AdminStates.ch_invite, F.text)
async def fsm_ch_invite(message: Message, state: FSMContext, db: Database) -> None:
    link = (message.text or "").strip()
    if not link.startswith("http"):
        await message.answer("⚠️ To'g'ri havola kiriting (https://t.me/...):")
        return
    data = await state.get_data()
    await db.add_channel(data["ch_id"], data["ch_title"], link)
    await state.clear()
    await message.answer(
        f"✅ Yopiq kanal qo'shildi: <b>{esc(data['ch_title'])}</b>!",
        reply_markup=main_menu_keyboard(True),
        parse_mode="HTML",
    )


# ---------- 5. VIP Prices & Payment Card ----------
async def _render_vip_cfg(target: Message | CallbackQuery, db: Database) -> None:
    plans = await db.get_vip_plans()
    card = await db.get_setting("payment_card", "Kiritilmagan")
    owner = await db.get_setting("payment_owner", "Bot Egasi")

    b = InlineKeyboardBuilder()
    for p in plans:
        b.row(
            InlineKeyboardButton(
                text=f"✏️ {p['name']}: {format_sum(int(p['price_uzs']))}",
                callback_data=f"vcfg:price:{p['plan_key']}",
            )
        )
    b.row(
        InlineKeyboardButton(text="💳 Karta raqamini o'zgartirish", callback_data="vcfg:card"),
        InlineKeyboardButton(text="👤 Karta egasini o'zgartirish", callback_data="vcfg:owner"),
    )
    b.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="adm:home"))

    text = (
        "💎 <b>VIP Narxlar va To'lov Sozlamalari</b>\n\n"
        f"💳 Karta: <code>{esc(card)}</code>\n"
        f"👤 Karta egasi: <b>{esc(owner)}</b>\n\n"
        "Narxni o'zgartirish uchun tarif ustiga bosing:"
    )
    if isinstance(target, CallbackQuery) and target.message:
        try:
            await target.message.edit_text(text, reply_markup=b.as_markup(), parse_mode="HTML")
            return
        except Exception:
            await target.message.answer(text, reply_markup=b.as_markup(), parse_mode="HTML")
    elif isinstance(target, Message):
        await target.answer(text, reply_markup=b.as_markup(), parse_mode="HTML")


@router.callback_query(F.data == "adm:vip_cfg")
async def cb_adm_vip_cfg(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await callback.answer()
    await _render_vip_cfg(callback, db)


@router.callback_query(F.data.startswith("vcfg:price:"))
async def cb_vcfg_price(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    plan_key = callback.data.split(":")[2]
    plan = await db.get_vip_plan(plan_key)
    await state.set_state(AdminStates.vip_price_value)
    await state.update_data(plan_key=plan_key)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            f"💰 <b>{esc(plan['name'])}</b> uchun yangi narxni so'mda kiriting (faqat raqam, masalan: <code>25000</code>):",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.vip_price_value, F.text)
async def fsm_vip_price_value(message: Message, state: FSMContext, db: Database) -> None:
    digits = "".join(ch for ch in (message.text or "") if ch.isdigit())
    if not digits:
        await message.answer("⚠️ Faqat raqam kiriting (masalan: 25000):")
        return
    data = await state.get_data()
    price = int(digits)
    await db.update_vip_plan_price(data["plan_key"], price)
    await state.clear()
    await message.answer(
        f"✅ Narx yangilandi: <b>{format_sum(price)}</b>",
        reply_markup=main_menu_keyboard(True),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "vcfg:card")
async def cb_vcfg_card(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await state.set_state(AdminStates.card_number)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "💳 Yangi karta raqamini kiriting (masalan: <code>8600 1234 5678 9012</code>):",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.card_number, F.text)
async def fsm_card_number(message: Message, state: FSMContext, db: Database) -> None:
    await db.set_setting("payment_card", (message.text or "").strip())
    await state.clear()
    await message.answer("✅ Karta raqami saqlandi!", reply_markup=main_menu_keyboard(True))


@router.callback_query(F.data == "vcfg:owner")
async def cb_vcfg_owner(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await state.set_state(AdminStates.card_owner)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "👤 Karta egasining ism-familiyasini kiriting:",
            reply_markup=cancel_reply_keyboard(),
        )


@router.message(AdminStates.card_owner, F.text)
async def fsm_card_owner(message: Message, state: FSMContext, db: Database) -> None:
    await db.set_setting("payment_owner", (message.text or "").strip())
    await state.clear()
    await message.answer("✅ Karta egasi saqlandi!", reply_markup=main_menu_keyboard(True))


# ---------- 6. Gift VIP & Pending Payments ----------
@router.callback_query(F.data == "adm:gift_vip")
async def cb_gift_vip(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await state.set_state(AdminStates.gift_user)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "🎁 <b>VIP Sovg'a qilish</b>\n\n"
            "Foydalanuvchining <b>Telegram ID</b> sini, <code>@username</code> ini yuboring,\n"
            "yoki o'sha odamning biror xabarini shu yerga forward qiling:",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.gift_user)
async def fsm_gift_user(message: Message, state: FSMContext, db: Database) -> None:
    target_id: int | None = None
    target_name = ""

    if message.forward_from:
        target_id = message.forward_from.id
        target_name = message.forward_from.full_name
    elif message.text:
        ident = message.text.strip()
        found = await db.find_user_by_identifier(ident)
        if found:
            target_id = int(found["user_id"])
            target_name = found.get("full_name") or str(target_id)
        elif ident.lstrip("-").isdigit():
            target_id = int(ident)
            target_name = f"ID {target_id}"
        else:
            await message.answer(
                "❌ Bunday @username bazada topilmadi (foydalanuvchi avval botga /start bosgan bo'lishi kerak) yoki Telegram ID raqamini kiriting:"
            )
            return
    else:
        await message.answer("⚠️ ID, @username yoki forward yuboring:")
        return

    await state.clear()
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text="🎁 1 Hafta (7 kun)", callback_data=f"giftdo:{target_id}:7"),
        InlineKeyboardButton(text="🎁 1 Oy (30 kun)", callback_data=f"giftdo:{target_id}:30"),
    )
    b.row(
        InlineKeyboardButton(text="🎁 3 Oy (90 kun)", callback_data=f"giftdo:{target_id}:90"),
        InlineKeyboardButton(text="✏️ Boshqa kun", callback_data=f"giftcustom:{target_id}"),
    )
    b.row(
        InlineKeyboardButton(text="🚫 VIP ni olib tashlash", callback_data=f"giftrevoke:{target_id}"),
        InlineKeyboardButton(text="🔙 Orqaga", callback_data="adm:home"),
    )
    await message.answer(
        f"👤 Tanlandi: <b>{esc(target_name)}</b> (<code>{target_id}</code>)\n\nQancha muddatga VIP sovg'a qilasiz?",
        reply_markup=b.as_markup(),
        parse_mode="HTML",
    )


async def _apply_gift(
    bot: Bot, db: Database, target_id: int, days: int
) -> str:
    until = await db.grant_vip(target_id, days)
    until_str = format_uz_time(until)
    try:
        await bot.send_message(
            target_id,
            f"🎁 <b>Tabriklaymiz!</b>\n\n"
            f"Bot egasi sizga <b>{days} kunlik VIP obuna</b> sovg'a qildi! 👑\n"
            f"⏳ Amal qilish muddati: <b>{until_str}</b> gacha.\n\n"
            "Endi siz <b>🔞 18+ VIP</b> bo'limiga kira olasiz va majburiy obunasiz foydalanasiz!",
            parse_mode="HTML",
        )
    except Exception:
        pass
    return until_str


@router.callback_query(F.data.startswith("giftdo:"))
async def cb_gift_do(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    _, uid_s, days_s = callback.data.split(":")
    uid, days = int(uid_s), int(days_s)
    until_str = await _apply_gift(bot, db, uid, days)
    await callback.answer("🎁 VIP sovg'a qilindi!", show_alert=True)
    if callback.message:
        await callback.message.answer(
            f"✅ <code>{uid}</code> foydalanuvchiga <b>{days} kunlik VIP</b> sovg'a qilindi (gacha: {until_str}).",
            reply_markup=main_menu_keyboard(True),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("giftcustom:"))
async def cb_gift_custom(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    uid = int(callback.data.split(":")[1])
    await state.set_state(AdminStates.gift_custom_days)
    await state.update_data(gift_uid=uid)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "✏️ Necha kunlik VIP bermoqchisiz? (masalan: <code>14</code>):",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.gift_custom_days, F.text)
async def fsm_gift_custom_days(
    message: Message, state: FSMContext, bot: Bot, db: Database
) -> None:
    txt = (message.text or "").strip()
    if not txt.isdigit() or int(txt) <= 0:
        await message.answer("⚠️ Musbat raqam kiriting:")
        return
    data = await state.get_data()
    uid = int(data["gift_uid"])
    days = int(txt)
    await state.clear()
    until_str = await _apply_gift(bot, db, uid, days)
    await message.answer(
        f"✅ <code>{uid}</code> ga <b>{days} kunlik VIP</b> berildi (gacha: {until_str}).",
        reply_markup=main_menu_keyboard(True),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("giftrevoke:"))
async def cb_gift_revoke(
    callback: CallbackQuery, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    uid = int(callback.data.split(":")[1])
    await db.revoke_vip(uid)
    await callback.answer("🚫 VIP olib tashlandi!", show_alert=True)
    if callback.message:
        await callback.message.answer(
            f"🚫 <code>{uid}</code> foydalanuvchidan VIP olib tashlandi.",
            parse_mode="HTML",
        )


# ---------- Payment Review ----------
@router.callback_query(F.data.startswith("pay_ok:"))
async def cb_pay_approve(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    payment_id = int(callback.data.split(":")[1])
    pay = await db.get_vip_payment(payment_id)
    if not pay:
        await callback.answer("To'lov topilmadi.", show_alert=True)
        return
    if pay["status"] != "pending":
        await callback.answer(f"Bu to'lov allaqachon ko'rib chiqilgan ({pay['status']}).", show_alert=True)
        return

    await db.set_vip_payment_status(payment_id, "approved", callback.from_user.id)
    until = await db.grant_vip(pay["user_id"], int(pay["days"]))
    until_str = format_uz_time(until)
    await callback.answer("✅ VIP tasdiqlandi!", show_alert=True)

    if callback.message:
        try:
            old_cap = callback.message.caption or callback.message.text or ""
            new_cap = old_cap + f"\n\n✅ <b>TASDIQLANDI</b> ({esc(callback.from_user.full_name)})"
            if callback.message.caption is not None:
                await callback.message.edit_caption(caption=new_cap, parse_mode="HTML")
            else:
                await callback.message.edit_text(new_cap, parse_mode="HTML")
        except Exception:
            pass

    try:
        await bot.send_message(
            pay["user_id"],
            f"🎉 <b>To'lovingiz tasdiqlandi!</b>\n\n"
            f"👑 Sizga <b>{pay['days']} kunlik VIP obuna</b> faollashtirildi!\n"
            f"⏳ Amal qilish muddati: <b>{until_str}</b> gacha.\n\n"
            "Endi barcha <b>🔞 18+ VIP</b> bo'limlar va obunasiz rejim ochiq!",
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.callback_query(F.data.startswith("pay_no:"))
async def cb_pay_reject(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    payment_id = int(callback.data.split(":")[1])
    pay = await db.get_vip_payment(payment_id)
    if not pay or pay["status"] != "pending":
        await callback.answer("Allaqachon ko'rib chiqilgan.", show_alert=True)
        return

    await db.set_vip_payment_status(payment_id, "rejected", callback.from_user.id)
    await callback.answer("❌ Rad etildi!", show_alert=True)
    if callback.message:
        try:
            old_cap = callback.message.caption or callback.message.text or ""
            new_cap = old_cap + f"\n\n❌ <b>RAD ETILDI</b> ({esc(callback.from_user.full_name)})"
            if callback.message.caption is not None:
                await callback.message.edit_caption(caption=new_cap, parse_mode="HTML")
            else:
                await callback.message.edit_text(new_cap, parse_mode="HTML")
        except Exception:
            pass

    try:
        await bot.send_message(
            pay["user_id"],
            "❌ <b>To'lov chekingiz rad etildi.</b>\nIltimos, to'lovni tekshirib qayta yuboring yoki admin bilan bog'laning.",
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.callback_query(F.data == "adm:pending_pay")
async def cb_pending_payments(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    pending = await db.get_pending_payments()
    await callback.answer()
    if not pending:
        if callback.message:
            await callback.message.answer("✅ Kutilayotgan to'lov cheklari yo'q.")
        return

    for pay in pending[:10]:
        u = await db.get_user(pay["user_id"])
        uname = f"@{u['username']}" if (u and u.get("username")) else str(pay["user_id"])
        cap = (
            f"💳 <b>Chek #{pay['id']}</b>\n"
            f"👤 {esc(u['full_name'] if u else '')} ({uname}) | <code>{pay['user_id']}</code>\n"
            f"⏳ {pay['days']} kun — {format_sum(int(pay['amount_uzs']))}"
        )
        try:
            await bot.send_photo(
                callback.from_user.id,
                photo=pay["receipt_file_id"],
                caption=cap,
                reply_markup=admin_payment_review_keyboard(pay["id"]),
                parse_mode="HTML",
            )
        except Exception:
            await bot.send_message(
                callback.from_user.id,
                cap,
                reply_markup=admin_payment_review_keyboard(pay["id"]),
                parse_mode="HTML",
            )


# ---------- 7. Promo Codes ----------
@router.callback_query(F.data == "adm:promos")
async def cb_adm_promos(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    promos = await db.list_promo_codes()
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="➕ Yangi promokod yaratish", callback_data="promo:create"))
    for p in promos:
        if p["is_active"]:
            b.row(
                InlineKeyboardButton(
                    text=f"🗑 {p['code']} ({p['days']}k | {p['used_count']}/{p['max_uses']})",
                    callback_data=f"promo:off:{p['code']}",
                )
            )
    b.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="adm:home"))
    await callback.answer()
    if callback.message:
        try:
            await callback.message.edit_text(
                "🎟 <b>Promokodlar</b>\nO'chirish uchun ustiga bosing:",
                reply_markup=b.as_markup(),
                parse_mode="HTML",
            )
        except Exception:
            await callback.message.answer(
                "🎟 <b>Promokodlar</b>",
                reply_markup=b.as_markup(),
                parse_mode="HTML",
            )


@router.callback_query(F.data == "promo:create")
async def cb_promo_create(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    await state.set_state(AdminStates.promo_input)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "🎟 Yangi promokod ma'lumotini quyidagi formatda yuboring:\n"
            "<code>KOD KUN LIMIT</code>\n\n"
            "Masalan: <code>YANGI2026 7 20</code> (7 kunlik VIP, 20 kishi uchun)",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.promo_input, F.text)
async def fsm_promo_input(message: Message, state: FSMContext, db: Database) -> None:
    parts = (message.text or "").strip().split()
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await message.answer("⚠️ Format xato! Misol: <code>VIP7 7 10</code>", parse_mode="HTML")
        return
    code, days, limit = parts[0].upper(), int(parts[1]), int(parts[2])
    await db.create_promo_code(code, days, limit)
    await state.clear()
    await message.answer(
        f"✅ Promokod yaratildi: <code>{esc(code)}</code> ({days} kun, {limit} marta)",
        reply_markup=main_menu_keyboard(True),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("promo:off:"))
async def cb_promo_off(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    code = callback.data.split(":")[2]
    await db.deactivate_promo_code(code)
    await callback.answer("Promokod o'chirildi!")
    await cb_adm_promos(callback, db, config)


# ---------- 8. Stats & Broadcast ----------
@router.callback_query(F.data == "adm:stats")
async def cb_adm_stats(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    s = await db.get_stats()
    text = (
        "📊 <b>BOT STATISTIKASI</b>\n\n"
        f"👥 Jami foydalanuvchilar: <b>{s['total_users']}</b>\n"
        f"🆕 Bugun qo'shilganlar: <b>{s['today_users']}</b>\n"
        f"👑 Faol VIP obunachilar: <b>{s['active_vips']}</b>\n\n"
        f"🎬 Kinolar: <b>{s['total_movies']}</b>\n"
        f"🍥 Animelar: <b>{s['total_animes']}</b>\n"
        f"🔞 18+ Kinolar: <b>{s['total_18_movies']}</b>\n"
        f"🔞 18+ Animelar: <b>{s['total_18_animes']}</b>\n"
        f"📼 Jami qismlar: <b>{s['total_episodes']}</b>\n"
        f"👁 Jami ko'rishlar: <b>{s['total_views']}</b>\n"
        f"💳 Kutilayotgan to'lovlar: <b>{s['pending_payments']}</b>"
    )
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="adm:home"))
    await callback.answer()
    if callback.message:
        try:
            await callback.message.edit_text(text, reply_markup=b.as_markup(), parse_mode="HTML")
        except Exception:
            await callback.message.answer(text, reply_markup=b.as_markup(), parse_mode="HTML")


@router.callback_query(F.data == "adm:broadcast")
async def cb_adm_broadcast(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="👥 Barchaga", callback_data="bc:all"))
    b.row(
        InlineKeyboardButton(text="👑 Faqat VIP", callback_data="bc:vip"),
        InlineKeyboardButton(text="🆓 Oddiy foydalanuvchilarga", callback_data="bc:non_vip"),
    )
    b.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="adm:home"))
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "📣 <b>Xabar tarqatish</b>\nKimga yubormoqchisiz?",
            reply_markup=b.as_markup(),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("bc:"))
async def cb_bc_target(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await require_admin_cb(callback, db, config):
        return
    mode = callback.data.split(":")[1]
    await state.set_state(AdminStates.broadcast_msg)
    await state.update_data(bc_mode=mode)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "✍️ Tarqatmoqchi bo'lgan xabaringizni (matn, rasm yoki video) yuboring:",
            reply_markup=cancel_reply_keyboard(),
        )


@router.message(AdminStates.broadcast_msg)
async def fsm_broadcast_send(
    message: Message, state: FSMContext, bot: Bot, db: Database
) -> None:
    data = await state.get_data()
    mode = data.get("bc_mode", "all")
    await state.clear()

    user_ids = await db.get_all_user_ids(mode)
    status_msg = await message.answer(
        f"🚀 Yuborish boshlandi ({len(user_ids)} ta foydalanuvchiga)...",
        reply_markup=main_menu_keyboard(True),
    )

    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await bot.copy_message(
                chat_id=uid,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await status_msg.edit_text(
        f"✅ <b>Xabar tarqatish tugadi!</b>\n\n📬 Yetkazildi: <b>{sent}</b>\n❌ Xatolik: <b>{failed}</b>",
        parse_mode="HTML",
    )


# ---------- 9. Owner Settings & Co-Admins ----------
@router.callback_query(F.data == "adm:admins")
async def cb_adm_admins(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await is_owner(db, config, callback.from_user.id):
        await callback.answer("⛔ Faqat bot egasi boshqara oladi!", show_alert=True)
        return
    admins = await db.get_admins()
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="➕ Admin qo'shish", callback_data="admm:add"))
    for aid in admins:
        b.row(
            InlineKeyboardButton(text=f"🗑 O'chirish: {aid}", callback_data=f"admm:del:{aid}")
        )
    b.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="adm:home"))
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            f"👮 <b>Adminlar boshqaruvi</b>\nBot egasi ID: <code>{await get_owner_id(db, config)}</code>\nQo'shimcha adminlar: {len(admins)} ta",
            reply_markup=b.as_markup(),
            parse_mode="HTML",
        )


@router.callback_query(F.data == "admm:add")
async def cb_admm_add(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await is_owner(db, config, callback.from_user.id):
        await callback.answer("⛔ Ruxsat yo'q!", show_alert=True)
        return
    await state.set_state(AdminStates.admin_add_id)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "👮 Yangi adminning <b>Telegram ID</b> raqamini kiriting:",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(AdminStates.admin_add_id, F.text)
async def fsm_admm_add(message: Message, state: FSMContext, db: Database) -> None:
    txt = (message.text or "").strip()
    if not txt.isdigit():
        await message.answer("⚠️ Faqat raqamli Telegram ID kiriting:")
        return
    await db.add_admin(int(txt), message.from_user.id)
    await state.clear()
    await message.answer(
        f"✅ <code>{txt}</code> admin qilib tayinlandi!",
        reply_markup=main_menu_keyboard(True),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("admm:del:"))
async def cb_admm_del(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await is_owner(db, config, callback.from_user.id):
        await callback.answer("⛔ Ruxsat yo'q!", show_alert=True)
        return
    aid = int(callback.data.split(":")[2])
    await db.remove_admin(aid)
    await callback.answer("Admin o'chirildi!")
    await cb_adm_admins(callback, db, config)


@router.callback_query(F.data == "adm:settings")
async def cb_adm_settings(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await is_owner(db, config, callback.from_user.id):
        await callback.answer("⛔ Faqat bot egasi o'zgartira oladi!", show_alert=True)
        return
    protect = await db.get_setting("protect_18plus", "1") == "1"
    support = await db.get_setting("support_username", "") or "Kiritilmagan"
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(
            text=f"🛡 18+ Forward himoyasi: {'YOQILGAN ✅' if protect else 'OCHIQ ❌'}",
            callback_data="set:toggle_protect",
        )
    )
    b.row(InlineKeyboardButton(text="📞 Aloqa (@username) ni sozlash", callback_data="set:support"))
    b.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="adm:home"))
    await callback.answer()
    if callback.message:
        try:
            await callback.message.edit_text(
                f"🛡 <b>Himoya & Aloqa sozlamalari</b>\n\n📞 Yordam: <b>{esc(support)}</b>",
                reply_markup=b.as_markup(),
                parse_mode="HTML",
            )
        except Exception:
            await callback.message.answer(
                f"🛡 <b>Himoya & Aloqa sozlamalari</b>\n\n📞 Yordam: <b>{esc(support)}</b>",
                reply_markup=b.as_markup(),
                parse_mode="HTML",
            )


@router.callback_query(F.data == "set:toggle_protect")
async def cb_toggle_protect(callback: CallbackQuery, db: Database, config: Config) -> None:
    if not await is_owner(db, config, callback.from_user.id):
        await callback.answer("⛔ Ruxsat yo'q!", show_alert=True)
        return
    cur = await db.get_setting("protect_18plus", "1")
    await db.set_setting("protect_18plus", "0" if cur == "1" else "1")
    await callback.answer("Saqlandi!")
    await cb_adm_settings(callback, db, config)


@router.callback_query(F.data == "set:support")
async def cb_set_support(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    if not await is_owner(db, config, callback.from_user.id):
        await callback.answer("⛔ Ruxsat yo'q!", show_alert=True)
        return
    await state.set_state(AdminStates.support_username)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "📞 Yordam / Aloqa uchun @username kiriting:",
            reply_markup=cancel_reply_keyboard(),
        )


@router.message(AdminStates.support_username, F.text)
async def fsm_set_support(message: Message, state: FSMContext, db: Database) -> None:
    await db.set_setting("support_username", (message.text or "").strip())
    await state.clear()
    await message.answer("✅ Aloqa username saqlandi!", reply_markup=main_menu_keyboard(True))
