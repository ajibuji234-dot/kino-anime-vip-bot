from __future__ import annotations

import asyncio
import logging
import os
import re
import sys

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, MenuButtonWebApp, WebAppInfo

from config import BASE_DIR, Config, load_config
from database import Database
from handlers import setup_routers
from webapp_server import register_webapp_routes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("kino_anime_vip_bot")

TUNNEL_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


async def start_health_server(port: int, bot: Bot, db: Database, config: Config) -> web.AppRunner:
    app = web.Application(client_max_size=25 * 1024 * 1024)
    register_webapp_routes(app, bot, db, config)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info("WebApp & Health HTTP server listening on port %s", port)
    return runner


async def apply_webapp_url(bot: Bot, config: Config, url: str) -> None:
    config.webapp_url = url
    if url.startswith("https://"):
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="🎬 Katalog",
                    web_app=WebAppInfo(url=url),
                )
            )
            logger.info("MenuButtonWebApp o'rnatildi: %s", url)
        except Exception as exc:
            logger.warning("MenuButtonWebApp o'rnatishda xatolik: %s", exc)


async def set_bot_commands(bot: Bot, config: Config) -> None:
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="🏠 Bosh menyu / Qayta ishga tushirish"),
            BotCommand(command="admin", description="⚙️ Admin Panel (faqat egasi/admin)"),
        ]
    )
    if config.webapp_url.startswith("https://"):
        await apply_webapp_url(bot, config, config.webapp_url)


async def tunnel_supervisor(bot: Bot, config: Config) -> None:
    """Keeps a Cloudflare Quick Tunnel alive locally and updates MenuButtonWebApp automatically."""
    cf_bin = os.path.join(BASE_DIR, "cloudflared.exe")
    if not os.path.exists(cf_bin):
        return

    while True:
        proc: asyncio.subprocess.Process | None = None
        try:
            proc = await asyncio.create_subprocess_exec(
                cf_bin,
                "tunnel",
                "--url",
                f"http://127.0.0.1:{config.web_port}",
                "--protocol",
                "http2",
                "--no-autoupdate",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            assert proc.stdout is not None
            while True:
                line_b = await proc.stdout.readline()
                if not line_b:
                    break
                line = line_b.decode("utf-8", errors="ignore").strip()
                m = TUNNEL_URL_RE.search(line)
                if m:
                    found_url = m.group(0)
                    if found_url != config.webapp_url:
                        await apply_webapp_url(bot, config, found_url)
                if "Unauthorized: Tunnel not found" in line:
                    logger.warning("Tunnel eskirgan, qayta ulanmoqda...")
                    proc.kill()
                    break
        except asyncio.CancelledError:
            if proc and proc.returncode is None:
                proc.kill()
            raise
        except Exception as exc:
            logger.warning("Tunnel supervisor error: %s", exc)
        finally:
            if proc and proc.returncode is None:
                try:
                    proc.kill()
                except Exception:
                    pass
        await asyncio.sleep(3)


async def main() -> None:
    config = load_config()
    if not config.bot_token:
        raise RuntimeError("BOT_TOKEN topilmadi! .env faylini tekshiring.")

    db = Database(config.db_path)
    await db.init()

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(setup_routers())

    dp["db"] = db
    dp["config"] = config

    await set_bot_commands(bot, config)
    runner = await start_health_server(config.web_port, bot, db, config)

    is_render = bool(os.getenv("RENDER") or os.getenv("RENDER_EXTERNAL_URL"))
    auto_tunnel = (os.getenv("AUTO_TUNNEL", "1") == "1") and not is_render
    tunnel_task: asyncio.Task | None = None
    if auto_tunnel:
        tunnel_task = asyncio.create_task(tunnel_supervisor(bot, config))

    me = await bot.get_me()
    logger.info("Bot ishga tushdi: @%s (ID: %s)", me.username, me.id)

    try:
        drop_pending = os.getenv("DROP_PENDING_UPDATES", "0") == "1"
        await dp.start_polling(bot, drop_pending_updates=drop_pending)
    finally:
        if tunnel_task:
            tunnel_task.cancel()
        await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
