from __future__ import annotations

import html
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InputMediaVideo, Message

from config import CATEGORIES, CATEGORY_SHORT, VIP_18_CATEGORIES, Config
from database import Database, format_sum
from keyboards import (
    admin_payment_review_keyboard,
    cancel_reply_keyboard,
    catalog_keyboard,
    main_menu_keyboard,
    media_card_keyboard,
    player_keyboard,
    simple_media_list_keyboard,
    subscription_keyboard,
    vip18_menu_keyboard,
    vip_locked_keyboard,
    vip_payment_confirm_keyboard,
    vip_plans_keyboard,
    webapp_inline_keyboard,
)
from services import (
    check_mandatory_subscriptions,
    format_uz_time,
    get_notify_admin_ids,
    get_owner_id,
    is_admin_or_owner,
    is_vip_or_privileged,
)

router = Router()

PAGE_SIZE = 8


class UserStates(StatesGroup):
    waiting_search = State()
    waiting_receipt = State()
    waiting_promo = State()


def esc(text: Any) -> str:
    return html.escape(str(text or ""))


def build_media_caption(media: dict[str, Any], episodes: list[dict[str, Any]]) -> str:
    cat_name = CATEGORIES.get(media["category"], media["category"])
    lines = [
        f"🎬 <b>{esc(media['title'])}</b>",
        f"🏷 Bo'lim: {cat_name}",
        f"🔑 Kod: <code>{esc(media['code'])}</code>",
    ]
    if media.get("year"):
        lines.append(f"📅 Yil: {esc(media['year'])}")
    if media.get("genre"):
        lines.append(f"🎭 Janr: {esc(media['genre'])}")
    lines.append(f"📼 Qismlar soni: {len(episodes)} ta")
    lines.append(f"👁 Ko'rishlar: {media.get('views', 0)}")
    if media.get("description"):
        lines.append("")
        lines.append(f"📝 {esc(media['description'])}")
    return "\n".join(lines)


def build_player_caption(
    media: dict[str, Any], ep: dict[str, Any], total_eps: int
) -> str:
    cat_short = CATEGORY_SHORT.get(media["category"], media["category"])
    ep_label = esc(ep.get("title") or f"{ep['episode_number']}-qism")
    lines = [
        f"🎬 <b>{esc(media['title'])}</b>",
        f"🎞 Qism: <b>{ep_label}</b> ({ep['episode_number']}/{total_eps})",
        f"🏷 {cat_short} • 🔑 Kod: <code>{esc(media['code'])}</code>",
        f"👁 Ko'rishlar: {media.get('views', 0)}",
    ]
    if total_eps > 1:
        lines.append("\n<i>👇 Pastdagi tugmalar orqali qismlarni almashtirishingiz mumkin</i>")
    return "\n".join(lines)


async def ensure_owner_claimed(db: Database, config: Config, user_id: int) -> None:
    if config.owner_id > 0:
        return
    current = await db.get_setting("owner_id", "0")
    if current == "0":
        await db.set_setting("owner_id", str(user_id))


async def gate_subscription(
    target: Message | CallbackQuery,
    bot: Bot,
    db: Database,
    config: Config,
    deep_link: str = "",
) -> bool:
    user_id = target.from_user.id
    ok, missing = await check_mandatory_subscriptions(bot, db, config, user_id)
    if ok:
        return True

    text = (
        "📢 <b>Botdan foydalanish uchun quyidagi kanallarga obuna bo'ling!</b>\n\n"
        "Obuna bo'lgach, <b>✅ Obunani tekshirish</b> tugmasini bosing.\n"
        "👑 <i>VIP obunachilar kanallarga obuna bo'lmasdan ham botdan foydalanishadi!</i>"
    )
    kb = subscription_keyboard(missing, deep_link=deep_link)
    if isinstance(target, CallbackQuery):
        await target.answer("Avval majburiy kanallarga obuna bo'ling!", show_alert=True)
        if target.message:
            await target.message.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await target.answer(text, reply_markup=kb, parse_mode="HTML")
    return False


async def show_media_card(
    target: Message | CallbackQuery,
    db: Database,
    config: Config,
    media: dict[str, Any],
    ep_page: int = 0,
    edit_if_possible: bool = False,
) -> None:
    user_id = target.from_user.id
    if media["category"] in VIP_18_CATEGORIES:
        if not await is_vip_or_privileged(db, config, user_id):
            lock_text = (
                "🔞 <b>18+ VIP Bo'limi</b>\n\n"
                "Bu kontent faqat <b>VIP obunachilar</b> uchun ochiq.\n"
                "VIP sotib olsangiz:\n"
                "• 🔞 18+ Kinolar va 18+ Animelar ochiladi\n"
                "• 📢 Majburiy obunasiz foydalanasiz\n"
                "• ⚡️ Barcha funksiyalar cheklovsiz!"
            )
            if isinstance(target, CallbackQuery) and target.message:
                await target.message.answer(
                    lock_text, reply_markup=vip_locked_keyboard(), parse_mode="HTML"
                )
            elif isinstance(target, Message):
                await target.answer(
                    lock_text, reply_markup=vip_locked_keyboard(), parse_mode="HTML"
                )
            return

    episodes = await db.get_episodes(media["id"])
    is_fav = await db.is_favorite(user_id, media["id"])
    likes, dislikes = await db.get_reaction_counts(media["id"])
    caption = build_media_caption(media, episodes)
    kb = media_card_keyboard(media, episodes, is_fav, likes, dislikes, ep_page=ep_page)

    if isinstance(target, CallbackQuery) and target.message:
        msg = target.message
        if edit_if_possible and msg.text is not None and not media.get("poster_file_id"):
            try:
                await msg.edit_text(caption, reply_markup=kb, parse_mode="HTML")
                return
            except Exception:
                pass
        if media.get("poster_file_id"):
            await msg.answer_photo(
                photo=media["poster_file_id"],
                caption=caption,
                reply_markup=kb,
                parse_mode="HTML",
            )
        else:
            await msg.answer(caption, reply_markup=kb, parse_mode="HTML")
    elif isinstance(target, Message):
        if media.get("poster_file_id"):
            await target.answer_photo(
                photo=media["poster_file_id"],
                caption=caption,
                reply_markup=kb,
                parse_mode="HTML",
            )
        else:
            await target.answer(caption, reply_markup=kb, parse_mode="HTML")


async def send_vip_menu(
    target: Message | CallbackQuery, db: Database, config: Config
) -> None:
    user_id = target.from_user.id
    user = await db.get_user(user_id)
    is_vip = await db.is_user_vip(user_id)
    plans = await db.get_vip_plans()

    if is_vip and user and user.get("vip_until"):
        status_line = f"✅ <b>VIP holatingiz: FAOL</b>\n⏳ Amal qilish muddati: <b>{format_uz_time(user['vip_until'])}</b>"
    else:
        status_line = "❌ <b>VIP holatingiz: Faol emas</b>"

    text = (
        "👑 <b>VIP OBUNA</b>\n\n"
        f"{status_line}\n\n"
        "<b>VIP imkoniyatlari:</b>\n"
        "• 📢 Majburiy obunasiz botdan foydalanish\n"
        "• 🔞 18+ Kinolar bo'limiga to'liq kirish\n"
        "• 🔞 18+ Animelar bo'limiga to'liq kirish\n"
        "• ⚡️ Barcha ko'p qismli kino va animelarni cheklovsiz ko'rish\n\n"
        "👇 <b>Tarifni tanlang:</b>"
    )
    kb = vip_plans_keyboard(plans)
    if isinstance(target, CallbackQuery) and target.message:
        try:
            await target.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            await target.message.answer(text, reply_markup=kb, parse_mode="HTML")
    elif isinstance(target, Message):
        await target.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(CommandStart())
async def cmd_start(
    message: Message, command: CommandObject, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    await state.clear()
    user = message.from_user
    await db.upsert_user(user.id, user.username, user.full_name)
    await ensure_owner_claimed(db, config, user.id)

    admin_flag = await is_admin_or_owner(db, config, user.id)
    deep_arg = (command.args or "").strip()

    if deep_arg == "vip":
        await message.answer(
            f"👋 Assalomu alaykum, <b>{esc(user.full_name)}</b>!",
            reply_markup=main_menu_keyboard(admin_flag),
            parse_mode="HTML",
        )
        await send_vip_menu(message, db, config)
        return

    if not await gate_subscription(message, bot, db, config, deep_link=deep_arg):
        return

    if deep_arg:
        media = await db.get_media_by_code(deep_arg)
        if media:
            await message.answer(
                "🎬 Topildi:", reply_markup=main_menu_keyboard(admin_flag)
            )
            await show_media_card(message, db, config, media)
            return

    if admin_flag:
        vip_badge = "🛡 Bot Egasi / Admin"
    elif await db.is_user_vip(user.id):
        vip_badge = "👑 VIP"
    else:
        vip_badge = "🆓 Oddiy"
    await message.answer(
        f"👋 Assalomu alaykum, <b>{esc(user.full_name)}</b>!\n\n"
        "🎬 <b>Kino & Anime VIP Bot</b>ga xush kelibsiz!\n"
        f"Sizning maqomingiz: <b>{vip_badge}</b>\n\n"
        "👇 Quyidagi menyudan bo'limni tanlang yoki kino/anime <b>kodini</b> yuboring:",
        reply_markup=main_menu_keyboard(admin_flag, config.webapp_url),
        parse_mode="HTML",
    )
    if config.webapp_url.startswith("https://"):
        await message.answer(
            "📱 <b>Web App (Mini App)</b> orqali ham kinolar, animelar, 18+ VIP va qismlarni qulay ko'rishingiz mumkin:",
            reply_markup=webapp_inline_keyboard(config.webapp_url),
            parse_mode="HTML",
        )


@router.message(F.text == "❌ Bekor qilish")
async def cancel_any_state(
    message: Message, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    admin_flag = await is_admin_or_owner(db, config, message.from_user.id)
    await message.answer(
        "🏠 Bosh menyuga qaytdingiz.",
        reply_markup=main_menu_keyboard(admin_flag),
    )


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(F.data == "go_home")
async def cb_go_home(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    admin_flag = await is_admin_or_owner(db, config, callback.from_user.id)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "🏠 <b>Bosh menyu</b>\nBo'limni tanlang yoki kino/anime kodini yuboring:",
            reply_markup=main_menu_keyboard(admin_flag),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("check_sub:"))
async def cb_check_sub(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    deep_link = callback.data.split(":", 1)[1]
    ok, missing = await check_mandatory_subscriptions(bot, db, config, callback.from_user.id)
    if not ok:
        await callback.answer("❌ Hali barcha kanallarga obuna bo'lmadingiz!", show_alert=True)
        if callback.message:
            try:
                await callback.message.edit_reply_markup(
                    reply_markup=subscription_keyboard(missing, deep_link=deep_link)
                )
            except Exception:
                pass
        return

    await callback.answer("✅ Obuna tasdiqlandi!", show_alert=True)
    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass

    admin_flag = await is_admin_or_owner(db, config, callback.from_user.id)
    if deep_link:
        media = await db.get_media_by_code(deep_link)
        if media:
            await show_media_card(callback, db, config, media)
            return

    if callback.message:
        await callback.message.answer(
            "✅ Rahmat! Endi botdan to'liq foydalanishingiz mumkin.",
            reply_markup=main_menu_keyboard(admin_flag),
        )


# ---------- Category & Menu Handlers ----------
async def open_category_view(
    target: Message | CallbackQuery,
    bot: Bot,
    db: Database,
    config: Config,
    category: str,
    page: int = 0,
    sort_by: str = "newest",
) -> None:
    user_id = target.from_user.id
    if not await gate_subscription(target, bot, db, config):
        return

    if category in VIP_18_CATEGORIES and not await is_vip_or_privileged(db, config, user_id):
        text = (
            "🔞 <b>18+ VIP Bo'limi qulflangan!</b>\n\n"
            "Ushbu bo'limga faqat <b>VIP obunachilar</b> kira oladi."
        )
        if isinstance(target, CallbackQuery):
            await target.answer("Bu bo'lim faqat VIP foydalanuvchilar uchun!", show_alert=True)
            if target.message:
                await target.message.answer(
                    text, reply_markup=vip_locked_keyboard(), parse_mode="HTML"
                )
        else:
            await target.answer(text, reply_markup=vip_locked_keyboard(), parse_mode="HTML")
        return

    items, total = await db.list_media_by_category(category, page=page, page_size=PAGE_SIZE, sort_by=sort_by)
    cat_title = CATEGORIES.get(category, category)
    if total == 0:
        text = f"{cat_title}\n\n😔 Hozircha bu bo'limda hech narsa yo'q."
        if isinstance(target, CallbackQuery) and target.message:
            await target.answer()
            try:
                await target.message.edit_text(
                    text,
                    reply_markup=simple_media_list_keyboard([], back_cb="go_home"),
                    parse_mode="HTML",
                )
                return
            except Exception:
                await target.message.answer(text, parse_mode="HTML")
                return
        elif isinstance(target, Message):
            await target.answer(text, parse_mode="HTML")
            return

    text = (
        f"{cat_title}\n"
        f"Jami: <b>{total}</b> ta • Tanlab ko'rishingiz mumkin:"
    )
    kb = catalog_keyboard(items, category, page, total, PAGE_SIZE, sort_by)
    if isinstance(target, CallbackQuery) and target.message:
        await target.answer()
        try:
            await target.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception:
            await target.message.answer(text, reply_markup=kb, parse_mode="HTML")
    elif isinstance(target, Message):
        await target.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(F.text == "🎬 Kinolar")
async def menu_movies(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    await state.clear()
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    await open_category_view(message, bot, db, config, "movie")


@router.message(F.text == "🍥 Animelar")
async def menu_animes(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    await state.clear()
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    await open_category_view(message, bot, db, config, "anime")


@router.message(F.text == "🔞 18+ VIP")
async def menu_18plus(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    await state.clear()
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    if not await is_vip_or_privileged(db, config, message.from_user.id):
        await message.answer(
            "🔞 <b>18+ VIP Bo'limi</b>\n\n"
            "Bu yerda <b>18+ Kinolar</b> va <b>18+ Animelar</b> joylashgan.\n"
            "🔒 Kirish faqat <b>VIP obuna</b> egalari uchun ochiq!",
            reply_markup=vip_locked_keyboard(),
            parse_mode="HTML",
        )
        return

    await message.answer(
        "🔞 <b>18+ VIP Bo'limi</b>\n\nQaysi bo'limni ko'rmoqchisiz?",
        reply_markup=vip18_menu_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "open_18plus")
async def cb_open_18plus(
    callback: CallbackQuery, db: Database, config: Config
) -> None:
    if not await is_vip_or_privileged(db, config, callback.from_user.id):
        await callback.answer("Faqat VIP foydalanuvchilar uchun!", show_alert=True)
        if callback.message:
            await callback.message.answer(
                "🔒 18+ bo'limi faqat VIP obunachilar uchun!",
                reply_markup=vip_locked_keyboard(),
            )
        return
    await callback.answer()
    if callback.message:
        try:
            await callback.message.edit_text(
                "🔞 <b>18+ VIP Bo'limi</b>\n\nQaysi bo'limni ko'rmoqchisiz?",
                reply_markup=vip18_menu_keyboard(),
                parse_mode="HTML",
            )
        except Exception:
            await callback.message.answer(
                "🔞 <b>18+ VIP Bo'limi</b>\n\nQaysi bo'limni ko'rmoqchisiz?",
                reply_markup=vip18_menu_keyboard(),
                parse_mode="HTML",
            )


@router.callback_query(F.data.startswith("cat:"))
async def cb_catalog(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    _, category, page_s, sort_by = callback.data.split(":")
    await open_category_view(callback, bot, db, config, category, page=int(page_s), sort_by=sort_by)


@router.callback_query(F.data.startswith("card:"))
async def cb_card(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    media_id = int(callback.data.split(":")[1])
    if not await gate_subscription(callback, bot, db, config):
        return
    media = await db.get_media_by_id(media_id)
    if not media:
        await callback.answer("❌ Kontent topilmadi.", show_alert=True)
        return
    await callback.answer()
    await show_media_card(callback, db, config, media)


@router.callback_query(F.data.startswith("cardp:"))
async def cb_card_page(
    callback: CallbackQuery, db: Database, config: Config
) -> None:
    _, media_id_s, page_s = callback.data.split(":")
    media = await db.get_media_by_id(int(media_id_s))
    if not media:
        await callback.answer("Topilmadi", show_alert=True)
        return
    episodes = await db.get_episodes(media["id"])
    is_fav = await db.is_favorite(callback.from_user.id, media["id"])
    likes, dislikes = await db.get_reaction_counts(media["id"])
    kb = media_card_keyboard(media, episodes, is_fav, likes, dislikes, ep_page=int(page_s))
    await callback.answer()
    if callback.message:
        try:
            await callback.message.edit_reply_markup(reply_markup=kb)
        except Exception:
            pass


# ---------- Video Player & Episode Switcher ----------
async def _play_or_switch(
    callback: CallbackQuery,
    bot: Bot,
    db: Database,
    config: Config,
    media_id: int,
    ep_num: int,
    switch_in_place: bool,
) -> None:
    user_id = callback.from_user.id
    if not await gate_subscription(callback, bot, db, config):
        return

    media = await db.get_media_by_id(media_id)
    if not media:
        await callback.answer("❌ Topilmadi.", show_alert=True)
        return

    if media["category"] in VIP_18_CATEGORIES and not await is_vip_or_privileged(db, config, user_id):
        await callback.answer("🔒 Bu kontent faqat VIP obunachilar uchun!", show_alert=True)
        if callback.message:
            await callback.message.answer(
                "🔞 Bu kontentni ko'rish uchun <b>VIP obuna</b> kerak.",
                reply_markup=vip_locked_keyboard(),
                parse_mode="HTML",
            )
        return

    episodes = await db.get_episodes(media_id)
    ep = next((e for e in episodes if e["episode_number"] == ep_num), None)
    if not ep:
        await callback.answer("❌ Bunday qism topilmadi.", show_alert=True)
        return

    if not switch_in_place:
        await db.increment_views(media_id)
        media["views"] = int(media.get("views", 0)) + 1

    is_fav = await db.is_favorite(user_id, media_id)
    likes, dislikes = await db.get_reaction_counts(media_id)
    caption = build_player_caption(media, ep, len(episodes))
    kb = player_keyboard(media, episodes, ep_num, is_fav, likes, dislikes)

    protect_18 = await db.get_setting("protect_18plus", "1")
    protect = (media["category"] in VIP_18_CATEGORIES) and (protect_18 == "1")

    await callback.answer()
    msg = callback.message
    if not msg:
        return

    if switch_in_place and msg.video is not None:
        try:
            await msg.edit_media(
                media=InputMediaVideo(
                    media=ep["video_file_id"],
                    caption=caption,
                    parse_mode="HTML",
                ),
                reply_markup=kb,
            )
            return
        except Exception:
            pass

    await msg.answer_video(
        video=ep["video_file_id"],
        caption=caption,
        reply_markup=kb,
        protect_content=protect,
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("play:"))
async def cb_play(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    _, media_id_s, ep_s = callback.data.split(":")
    await _play_or_switch(callback, bot, db, config, int(media_id_s), int(ep_s), switch_in_place=False)


@router.callback_query(F.data.startswith("switch:"))
async def cb_switch(
    callback: CallbackQuery, bot: Bot, db: Database, config: Config
) -> None:
    _, media_id_s, ep_s = callback.data.split(":")
    await _play_or_switch(callback, bot, db, config, int(media_id_s), int(ep_s), switch_in_place=True)


# ---------- Favorites & Reactions ----------
@router.callback_query(F.data.startswith("fav:"))
async def cb_favorite(
    callback: CallbackQuery, db: Database, config: Config
) -> None:
    _, media_id_s, ep_s = callback.data.split(":")
    media_id = int(media_id_s)
    ep_num = int(ep_s)
    added = await db.toggle_favorite(callback.from_user.id, media_id)
    await callback.answer("❤️ Sevimlilarga qo'shildi!" if added else "💔 Sevimlilardan olib tashlandi!")

    media = await db.get_media_by_id(media_id)
    if not media or not callback.message:
        return
    episodes = await db.get_episodes(media_id)
    likes, dislikes = await db.get_reaction_counts(media_id)
    if ep_num > 0:
        kb = player_keyboard(media, episodes, ep_num, added, likes, dislikes)
    else:
        kb = media_card_keyboard(media, episodes, added, likes, dislikes)
    try:
        await callback.message.edit_reply_markup(reply_markup=kb)
    except Exception:
        pass


@router.callback_query(F.data.startswith("react:"))
async def cb_react(
    callback: CallbackQuery, db: Database, config: Config
) -> None:
    _, media_id_s, val_s, ep_s = callback.data.split(":")
    media_id = int(media_id_s)
    val = int(val_s)
    ep_num = int(ep_s)
    await db.set_reaction(callback.from_user.id, media_id, val)
    await callback.answer("👍 Bahoyingiz saqlandi!")

    media = await db.get_media_by_id(media_id)
    if not media or not callback.message:
        return
    episodes = await db.get_episodes(media_id)
    is_fav = await db.is_favorite(callback.from_user.id, media_id)
    likes, dislikes = await db.get_reaction_counts(media_id)
    if ep_num > 0:
        kb = player_keyboard(media, episodes, ep_num, is_fav, likes, dislikes)
    else:
        kb = media_card_keyboard(media, episodes, is_fav, likes, dislikes)
    try:
        await callback.message.edit_reply_markup(reply_markup=kb)
    except Exception:
        pass


# ---------- Search, Top/New, Favorites ----------
@router.message(F.text == "🔍 Kod / Qidirish")
async def menu_search(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    if not await gate_subscription(message, bot, db, config):
        return
    await state.set_state(UserStates.waiting_search)
    await message.answer(
        "🔍 <b>Qidirish</b>\n\nKino yoki anime <b>kodini</b> (masalan: <code>101</code>) yoki <b>nomini</b> yozib yuboring:",
        reply_markup=cancel_reply_keyboard(),
        parse_mode="HTML",
    )


@router.message(UserStates.waiting_search, F.text)
async def handle_search_query(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    await state.clear()
    admin_flag = await is_admin_or_owner(db, config, message.from_user.id)
    query = (message.text or "").strip()
    await _run_search(message, bot, db, config, query, admin_flag)


async def _run_search(
    message: Message, bot: Bot, db: Database, config: Config, query: str, admin_flag: bool
) -> None:
    if not await gate_subscription(message, bot, db, config):
        return
    exact = await db.get_media_by_code(query)
    if exact:
        await message.answer("🔍 Natija:", reply_markup=main_menu_keyboard(admin_flag))
        await show_media_card(message, db, config, exact)
        return

    include_18 = await is_vip_or_privileged(db, config, message.from_user.id)
    results = await db.search_media(query, include_18plus=include_18)
    if not results:
        await message.answer(
            f"😔 <b>{esc(query)}</b> bo'yicha hech narsa topilmadi.\nKodni to'g'ri kiritganingizni tekshiring.",
            reply_markup=main_menu_keyboard(admin_flag),
            parse_mode="HTML",
        )
        return

    await message.answer(
        f"🔍 <b>{esc(query)}</b> bo'yicha topilganlar ({len(results)} ta):",
        reply_markup=simple_media_list_keyboard(results),
        parse_mode="HTML",
    )


@router.message(F.text == "🔥 Top & Yangi")
async def menu_top_new(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    await state.clear()
    if not await gate_subscription(message, bot, db, config):
        return
    include_18 = await is_vip_or_privileged(db, config, message.from_user.id)
    top_items = await db.list_top_or_new(include_18plus=include_18, sort_by="views", limit=10)
    if not top_items:
        await message.answer("😔 Hozircha kontent qo'shilmagan.")
        return
    await message.answer(
        "🔥 <b>Eng ko'p ko'rilgan Top-10 kino va animelar:</b>",
        reply_markup=simple_media_list_keyboard(top_items),
        parse_mode="HTML",
    )


@router.message(F.text == "❤️ Sevimlilar")
async def menu_favorites(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    await state.clear()
    if not await gate_subscription(message, bot, db, config):
        return
    include_18 = await is_vip_or_privileged(db, config, message.from_user.id)
    favs = await db.list_favorites(message.from_user.id, include_18plus=include_18)
    if not favs:
        await message.answer(
            "❤️ <b>Sevimlilar ro'yxatingiz bo'sh.</b>\nKino yoki anime kartochkasidan <b>❤️ Sevimlilarga</b> tugmasini bosing.",
            parse_mode="HTML",
        )
        return
    await message.answer(
        f"❤️ <b>Sizning sevimlilaringiz ({len(favs)} ta):</b>",
        reply_markup=simple_media_list_keyboard(favs),
        parse_mode="HTML",
    )


# ---------- VIP, Payments & Promo ----------
@router.message(F.text == "👑 VIP Obuna")
async def menu_vip(
    message: Message, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    await send_vip_menu(message, db, config)


@router.callback_query(F.data == "open_vip")
async def cb_open_vip(
    callback: CallbackQuery, db: Database, config: Config
) -> None:
    await callback.answer()
    await send_vip_menu(callback, db, config)


@router.callback_query(F.data.startswith("vip_buy:"))
async def cb_vip_buy(
    callback: CallbackQuery, db: Database, config: Config
) -> None:
    plan_key = callback.data.split(":")[1]
    plan = await db.get_vip_plan(plan_key)
    if not plan:
        await callback.answer("❌ Tarif topilmadi.", show_alert=True)
        return

    card = await db.get_setting("payment_card", "Kiritilmagan")
    owner = await db.get_setting("payment_owner", "Bot Egasi")
    support = await db.get_setting("support_username", "")
    support_line = f"\n💬 Savollar uchun: @{esc(support.lstrip('@'))}" if support else ""

    text = (
        f"💳 <b>{esc(plan['name'])} sotib olish</b>\n\n"
        f"⏳ Muddat: <b>{plan['days']} kun</b>\n"
        f"💰 Narxi: <b>{format_sum(int(plan['price_uzs']))}</b>\n\n"
        f"💳 Karta raqami: <code>{esc(card)}</code>\n"
        f"👤 Karta egasi: <b>{esc(owner)}</b>\n\n"
        "1️⃣ Yuqoridagi kartaga to'lov qiling.\n"
        "2️⃣ <b>📸 To'lov chekini yuborish</b> tugmasini bosib chek rasmini yuboring.\n"
        "3️⃣ Admin tasdiqlashi bilan VIP avtomatik faollashadi!"
        f"{support_line}"
    )
    await callback.answer()
    if callback.message:
        try:
            await callback.message.edit_text(
                text,
                reply_markup=vip_payment_confirm_keyboard(plan_key),
                parse_mode="HTML",
            )
        except Exception:
            await callback.message.answer(
                text,
                reply_markup=vip_payment_confirm_keyboard(plan_key),
                parse_mode="HTML",
            )


@router.callback_query(F.data.startswith("send_receipt:"))
async def cb_send_receipt(
    callback: CallbackQuery, state: FSMContext, db: Database
) -> None:
    plan_key = callback.data.split(":")[1]
    plan = await db.get_vip_plan(plan_key)
    if not plan:
        await callback.answer("❌ Tarif topilmadi.", show_alert=True)
        return
    await state.set_state(UserStates.waiting_receipt)
    await state.update_data(plan_key=plan_key)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            f"📸 <b>{esc(plan['name'])}</b> ({format_sum(int(plan['price_uzs']))}) uchun to'lov cheki rasmini (yoki faylini) yuboring:",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(UserStates.waiting_receipt, F.photo | F.document)
async def handle_receipt_upload(
    message: Message, state: FSMContext, bot: Bot, db: Database, config: Config
) -> None:
    data = await state.get_data()
    plan_key = data.get("plan_key", "month1")
    plan = await db.get_vip_plan(plan_key)
    if not plan:
        await state.clear()
        await message.answer("❌ Tarif topilmadi.")
        return

    file_id = message.photo[-1].file_id if message.photo else message.document.file_id
    is_photo = bool(message.photo)

    payment_id = await db.create_vip_payment(
        user_id=message.from_user.id,
        plan_key=plan_key,
        days=int(plan["days"]),
        amount_uzs=int(plan["price_uzs"]),
        receipt_file_id=file_id,
    )
    await state.clear()
    admin_flag = await is_admin_or_owner(db, config, message.from_user.id)
    await message.answer(
        "✅ <b>Chekingiz qabul qilindi!</b>\nAdmin tekshirgandan so'ng VIP obunangiz avtomatik faollashadi va sizga xabar keladi.",
        reply_markup=main_menu_keyboard(admin_flag),
        parse_mode="HTML",
    )

    # Notify admins
    uname = f"@{message.from_user.username}" if message.from_user.username else "yo'q"
    admin_caption = (
        f"💳 <b>Yangi VIP to'lov cheki #{payment_id}</b>\n\n"
        f"👤 Foydalanuvchi: <b>{esc(message.from_user.full_name)}</b> ({uname})\n"
        f"🆔 ID: <code>{message.from_user.id}</code>\n"
        f"📦 Tarif: <b>{esc(plan['name'])}</b> ({plan['days']} kun)\n"
        f"💰 Summa: <b>{format_sum(int(plan['price_uzs']))}</b>"
    )
    for aid in await get_notify_admin_ids(db, config):
        try:
            if is_photo:
                await bot.send_photo(
                    aid,
                    photo=file_id,
                    caption=admin_caption,
                    reply_markup=admin_payment_review_keyboard(payment_id),
                    parse_mode="HTML",
                )
            else:
                await bot.send_document(
                    aid,
                    document=file_id,
                    caption=admin_caption,
                    reply_markup=admin_payment_review_keyboard(payment_id),
                    parse_mode="HTML",
                )
        except Exception:
            pass


@router.message(UserStates.waiting_receipt)
async def handle_receipt_invalid(message: Message) -> None:
    await message.answer("⚠️ Iltimos, to'lov chekining <b>rasmini</b> (screenshot) yuboring yoki ❌ Bekor qilish ni bosing.", parse_mode="HTML")


@router.callback_query(F.data == "enter_promo")
async def cb_enter_promo(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(UserStates.waiting_promo)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "🎟 <b>Promokodni kiriting:</b>",
            reply_markup=cancel_reply_keyboard(),
            parse_mode="HTML",
        )


@router.message(UserStates.waiting_promo, F.text)
async def handle_promo_code(
    message: Message, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    ok, msg_text, until = await db.redeem_promo_code(message.from_user.id, message.text or "")
    admin_flag = await is_admin_or_owner(db, config, message.from_user.id)
    if ok and until:
        msg_text += f"\n⏳ VIP muddati: <b>{format_uz_time(until)}</b> gacha."
    await message.answer(
        msg_text,
        reply_markup=main_menu_keyboard(admin_flag),
        parse_mode="HTML",
    )


# ---------- Profile ----------
@router.message(F.text == "👤 Profilim")
async def menu_profile(
    message: Message, state: FSMContext, db: Database, config: Config
) -> None:
    await state.clear()
    u = message.from_user
    await db.upsert_user(u.id, u.username, u.full_name)
    user_row = await db.get_user(u.id)
    is_vip = await db.is_user_vip(u.id)
    is_adm = await is_admin_or_owner(db, config, u.id)
    favs = await db.list_favorites(u.id, include_18plus=is_vip or is_adm)
    support = await db.get_setting("support_username", "")

    if is_adm:
        status = "🛡 Admin / Bot Egasi"
    elif is_vip and user_row:
        status = f"👑 VIP (gacha: {format_uz_time(user_row['vip_until'])})"
    else:
        status = "🆓 Oddiy foydalanuvchi"

    support_line = f"\n📞 Yordam: @{esc(support.lstrip('@'))}" if support else ""
    text = (
        "👤 <b>Mening Profilim</b>\n\n"
        f"🪪 Ism: <b>{esc(u.full_name)}</b>\n"
        f"🆔 ID: <code>{u.id}</code>\n"
        f"📊 Maqom: <b>{status}</b>\n"
        f"❤️ Sevimlilar: <b>{len(favs)} ta</b>"
        f"{support_line}"
    )
    await message.answer(text, parse_mode="HTML")


# ---------- Fallback: Direct Code or Name Search ----------
@router.message(F.text & ~F.text.startswith("/"))
async def handle_direct_code_or_search(
    message: Message, bot: Bot, db: Database, config: Config
) -> None:
    text = (message.text or "").strip()
    if not text:
        return
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    admin_flag = await is_admin_or_owner(db, config, message.from_user.id)
    await _run_search(message, bot, db, config, text, admin_flag)
