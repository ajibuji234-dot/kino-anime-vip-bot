from __future__ import annotations

from typing import Any, Optional

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

from config import CATEGORIES, CATEGORY_SHORT
from database import format_sum


# ---------- Main Reply Menu ----------
def webapp_inline_keyboard(webapp_url: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🌐 Mini App (Katalog & Player)",
            web_app=WebAppInfo(url=webapp_url),
        )
    )
    return builder.as_markup()


def main_menu_keyboard(is_admin: bool = False, webapp_url: str = "") -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    if webapp_url.startswith("https://"):
        builder.row(
            KeyboardButton(
                text="🌐 Mini App (Katalog)",
                web_app=WebAppInfo(url=webapp_url),
            )
        )
    builder.row(
        KeyboardButton(text="🎬 Kinolar"),
        KeyboardButton(text="🍥 Animelar"),
    )
    builder.row(
        KeyboardButton(text="🔞 18+ VIP"),
        KeyboardButton(text="🔍 Kod / Qidirish"),
    )
    builder.row(
        KeyboardButton(text="🔥 Top & Yangi"),
        KeyboardButton(text="❤️ Sevimlilar"),
    )
    builder.row(
        KeyboardButton(text="👑 VIP Obuna"),
        KeyboardButton(text="👤 Profilim"),
    )
    if is_admin:
        builder.row(KeyboardButton(text="⚙️ Admin Panel"))
    return builder.as_markup(resize_keyboard=True)


def cancel_reply_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text="❌ Bekor qilish"))
    return builder.as_markup(resize_keyboard=True)


# ---------- Mandatory Subscription ----------
def subscription_keyboard(
    channels: list[dict[str, Any]], deep_link: str = ""
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for ch in channels:
        builder.row(
            InlineKeyboardButton(
                text=f"📢 {ch['title']}",
                url=ch["invite_link"],
            )
        )
    cb = f"check_sub:{deep_link}" if len(f"check_sub:{deep_link}") <= 64 else "check_sub:"
    builder.row(
        InlineKeyboardButton(text="✅ Obunani tekshirish", callback_data=cb),
    )
    builder.row(
        InlineKeyboardButton(text="👑 VIP olish (Obunasiz kirish)", callback_data="open_vip"),
    )
    return builder.as_markup()


# ---------- Catalog & Media Player ----------
def catalog_keyboard(
    items: list[dict[str, Any]],
    category: str,
    page: int,
    total: int,
    page_size: int,
    sort_by: str,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    # Sort toggle row
    new_label = "• 🆕 Yangi •" if sort_by == "newest" else "🆕 Yangi"
    top_label = "• 🔥 Mashhur •" if sort_by == "views" else "🔥 Mashhur"
    builder.row(
        InlineKeyboardButton(text=new_label, callback_data=f"cat:{category}:0:newest"),
        InlineKeyboardButton(text=top_label, callback_data=f"cat:{category}:0:views"),
    )

    for item in items:
        ep_count = int(item.get("episode_count", 0))
        ep_tag = f" [{ep_count} qism]" if ep_count > 1 else ""
        title = item["title"]
        if len(title) > 28:
            title = title[:27] + "…"
        builder.row(
            InlineKeyboardButton(
                text=f"🎬 {title}{ep_tag} • #{item['code']}",
                callback_data=f"card:{item['id']}",
            )
        )

    # Pagination
    nav_buttons: list[InlineKeyboardButton] = []
    if page > 0:
        nav_buttons.append(
            InlineKeyboardButton(
                text="⬅️ Oldingi", callback_data=f"cat:{category}:{page - 1}:{sort_by}"
            )
        )
    total_pages = max(1, (total + page_size - 1) // page_size)
    nav_buttons.append(
        InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop")
    )
    if (page + 1) * page_size < total:
        nav_buttons.append(
            InlineKeyboardButton(
                text="Keyingi ➡️", callback_data=f"cat:{category}:{page + 1}:{sort_by}"
            )
        )
    builder.row(*nav_buttons)

    if category in ("vip18_movie", "vip18_anime"):
        builder.row(
            InlineKeyboardButton(text="🔞 18+ Bo'limlar", callback_data="open_18plus"),
            InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="go_home"),
        )
    else:
        builder.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="go_home"))

    return builder.as_markup()


def media_card_keyboard(
    media: dict[str, Any],
    episodes: list[dict[str, Any]],
    is_fav: bool,
    likes: int,
    dislikes: int,
    ep_page: int = 0,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    media_id = media["id"]

    if episodes:
        first_ep = episodes[0]["episode_number"]
        watch_text = "▶️ Tomosha qilish" if len(episodes) == 1 else f"▶️ 1-qismdan boshlash ({len(episodes)} qism)"
        builder.row(
            InlineKeyboardButton(
                text=watch_text,
                callback_data=f"play:{media_id}:{first_ep}",
            )
        )

        # Episode grid if multiple episodes
        if len(episodes) > 1:
            per_page = 15
            start = ep_page * per_page
            chunk = episodes[start : start + per_page]
            row_btns: list[InlineKeyboardButton] = []
            for ep in chunk:
                num = ep["episode_number"]
                row_btns.append(
                    InlineKeyboardButton(
                        text=f"{num}-qism",
                        callback_data=f"play:{media_id}:{num}",
                    )
                )
                if len(row_btns) == 3:
                    builder.row(*row_btns)
                    row_btns = []
            if row_btns:
                builder.row(*row_btns)

            if len(episodes) > per_page:
                p_nav: list[InlineKeyboardButton] = []
                if ep_page > 0:
                    p_nav.append(
                        InlineKeyboardButton(
                            text="⬅️ Qismlar", callback_data=f"cardp:{media_id}:{ep_page - 1}"
                        )
                    )
                if start + per_page < len(episodes):
                    p_nav.append(
                        InlineKeyboardButton(
                            text="Qismlar ➡️", callback_data=f"cardp:{media_id}:{ep_page + 1}"
                        )
                    )
                if p_nav:
                    builder.row(*p_nav)

    fav_text = "💔 Sevimlilardan olish" if is_fav else "❤️ Sevimlilarga"
    builder.row(
        InlineKeyboardButton(text=f"👍 {likes}", callback_data=f"react:{media_id}:1:0"),
        InlineKeyboardButton(text=f"👎 {dislikes}", callback_data=f"react:{media_id}:-1:0"),
        InlineKeyboardButton(text=fav_text, callback_data=f"fav:{media_id}:0"),
    )

    builder.row(
        InlineKeyboardButton(
            text=f"📂 {CATEGORIES.get(media['category'], 'Katalog')}",
            callback_data=f"cat:{media['category']}:0:newest",
        ),
        InlineKeyboardButton(text="🏠 Menyu", callback_data="go_home"),
    )
    return builder.as_markup()


def player_keyboard(
    media: dict[str, Any],
    episodes: list[dict[str, Any]],
    current_ep_num: int,
    is_fav: bool,
    likes: int,
    dislikes: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    media_id = media["id"]
    ep_nums = [e["episode_number"] for e in episodes]

    if len(ep_nums) > 1 and current_ep_num in ep_nums:
        idx = ep_nums.index(current_ep_num)

        # Prev / Current / Next row
        nav: list[InlineKeyboardButton] = []
        if idx > 0:
            nav.append(
                InlineKeyboardButton(
                    text="⬅️ Oldingi qism",
                    callback_data=f"switch:{media_id}:{ep_nums[idx - 1]}",
                )
            )
        nav.append(
            InlineKeyboardButton(
                text=f"📋 {current_ep_num}-qism ({idx + 1}/{len(ep_nums)})",
                callback_data=f"card:{media_id}",
            )
        )
        if idx + 1 < len(ep_nums):
            nav.append(
                InlineKeyboardButton(
                    text="Keyingi qism ➡️",
                    callback_data=f"switch:{media_id}:{ep_nums[idx + 1]}",
                )
            )
        builder.row(*nav)

        # Quick episode selector window (up to 5 pills around current)
        half = 2
        w_start = max(0, idx - half)
        w_end = min(len(ep_nums), w_start + 5)
        w_start = max(0, w_end - 5)
        pills: list[InlineKeyboardButton] = []
        for n in ep_nums[w_start:w_end]:
            label = f"• {n} •" if n == current_ep_num else str(n)
            cb = "noop" if n == current_ep_num else f"switch:{media_id}:{n}"
            pills.append(InlineKeyboardButton(text=label, callback_data=cb))
        builder.row(*pills)

    fav_text = "💔 Olish" if is_fav else "❤️ Saqlash"
    builder.row(
        InlineKeyboardButton(text=f"👍 {likes}", callback_data=f"react:{media_id}:1:{current_ep_num}"),
        InlineKeyboardButton(text=f"👎 {dislikes}", callback_data=f"react:{media_id}:-1:{current_ep_num}"),
        InlineKeyboardButton(text=fav_text, callback_data=f"fav:{media_id}:{current_ep_num}"),
    )
    builder.row(
        InlineKeyboardButton(
            text=f"📂 {CATEGORY_SHORT.get(media['category'], 'Katalog')}",
            callback_data=f"cat:{media['category']}:0:newest",
        ),
        InlineKeyboardButton(text="📋 Barcha qismlar", callback_data=f"card:{media_id}"),
    )
    return builder.as_markup()


def simple_media_list_keyboard(
    items: list[dict[str, Any]], back_cb: str = "go_home"
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in items:
        ep_count = int(item.get("episode_count", 0))
        cat_icon = CATEGORY_SHORT.get(item["category"], "🎬").split()[0]
        ep_tag = f" [{ep_count}q]" if ep_count > 1 else ""
        title = item["title"]
        if len(title) > 28:
            title = title[:27] + "…"
        builder.row(
            InlineKeyboardButton(
                text=f"{cat_icon} {title}{ep_tag} • #{item['code']}",
                callback_data=f"card:{item['id']}",
            )
        )
    builder.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data=back_cb))
    return builder.as_markup()


# ---------- 18+ VIP & VIP Purchase ----------
def vip18_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🔞 18+ Kinolar", callback_data="cat:vip18_movie:0:newest"),
        InlineKeyboardButton(text="🔞 18+ Animelar", callback_data="cat:vip18_anime:0:newest"),
    )
    builder.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="go_home"))
    return builder.as_markup()


def vip_locked_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="👑 VIP Obuna sotib olish", callback_data="open_vip"))
    builder.row(InlineKeyboardButton(text="🎟 Promokod kiritish", callback_data="enter_promo"))
    builder.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="go_home"))
    return builder.as_markup()


def vip_plans_keyboard(plans: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in plans:
        builder.row(
            InlineKeyboardButton(
                text=f"👑 {p['name']} — {format_sum(int(p['price_uzs']))}",
                callback_data=f"vip_buy:{p['plan_key']}",
            )
        )
    builder.row(InlineKeyboardButton(text="🎟 Promokod orqali olish", callback_data="enter_promo"))
    builder.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="go_home"))
    return builder.as_markup()


def vip_payment_confirm_keyboard(plan_key: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📸 To'lov chekini yuborish", callback_data=f"send_receipt:{plan_key}"
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Tariflarga qaytish", callback_data="open_vip"))
    return builder.as_markup()


def admin_payment_review_keyboard(payment_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Tasdiqlash (VIP berish)", callback_data=f"pay_ok:{payment_id}"),
        InlineKeyboardButton(text="❌ Rad etish", callback_data=f"pay_no:{payment_id}"),
    )
    return builder.as_markup()


# ---------- Admin Keyboards ----------
def admin_panel_keyboard(is_owner_flag: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ Kino / Anime qo'shish", callback_data="adm:add_media"),
        InlineKeyboardButton(text="📼 Qism qo'shish", callback_data="adm:add_ep"),
    )
    builder.row(
        InlineKeyboardButton(text="✏️ Tahrirlash / O'chirish", callback_data="adm:manage_media"),
        InlineKeyboardButton(text="📢 Majburiy obuna", callback_data="adm:channels"),
    )
    builder.row(
        InlineKeyboardButton(text="💎 VIP Narxlar & Karta", callback_data="adm:vip_cfg"),
        InlineKeyboardButton(text="🎁 VIP Sovg'a qilish", callback_data="adm:gift_vip"),
    )
    builder.row(
        InlineKeyboardButton(text="🎟 Promokodlar", callback_data="adm:promos"),
        InlineKeyboardButton(text="💳 Kutilayotgan cheklar", callback_data="adm:pending_pay"),
    )
    builder.row(
        InlineKeyboardButton(text="📊 Statistika", callback_data="adm:stats"),
        InlineKeyboardButton(text="📣 Xabar tarqatish", callback_data="adm:broadcast"),
    )
    if is_owner_flag:
        builder.row(
            InlineKeyboardButton(text="👮 Adminlar", callback_data="adm:admins"),
            InlineKeyboardButton(text="🛡 Himoya & Aloqa", callback_data="adm:settings"),
        )
    builder.row(InlineKeyboardButton(text="🏠 Foydalanuvchi menyusi", callback_data="go_home"))
    return builder.as_markup()


def admin_category_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🎬 Kino", callback_data="adm_cat:movie"),
        InlineKeyboardButton(text="🍥 Anime", callback_data="adm_cat:anime"),
    )
    builder.row(
        InlineKeyboardButton(text="🔞 18+ Kino (VIP)", callback_data="adm_cat:vip18_movie"),
        InlineKeyboardButton(text="🔞 18+ Anime (VIP)", callback_data="adm_cat:vip18_anime"),
    )
    builder.row(InlineKeyboardButton(text="❌ Bekor qilish", callback_data="adm:home"))
    return builder.as_markup()


def skip_or_cancel_keyboard(skip_cb: str = "adm:skip") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⏭ O'tkazib yuborish", callback_data=skip_cb),
        InlineKeyboardButton(text="❌ Bekor qilish", callback_data="adm:home"),
    )
    return builder.as_markup()


def finish_episodes_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Saqlash va tugatish", callback_data="adm:finish_ep"),
    )
    builder.row(InlineKeyboardButton(text="❌ Bekor qilish", callback_data="adm:home"))
    return builder.as_markup()
