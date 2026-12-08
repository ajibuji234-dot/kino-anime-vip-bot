import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


@dataclass
class Config:
    bot_token: str
    owner_id: int
    db_path: str
    web_port: int
    webapp_url: str = ""


CATEGORIES = {
    "movie": "🎬 Kinolar",
    "anime": "🍥 Animelar",
    "vip18_movie": "🔞 18+ Kinolar",
    "vip18_anime": "🔞 18+ Animelar",
}

CATEGORY_SHORT = {
    "movie": "🎬 Kino",
    "anime": "🍥 Anime",
    "vip18_movie": "🔞 18+ Kino",
    "vip18_anime": "🔞 18+ Anime",
}

VIP_18_CATEGORIES = {"vip18_movie", "vip18_anime"}

DEFAULT_VIP_PLANS = [
    ("week1", "1 Haftalik VIP", 7, 15000),
    ("month1", "1 Oylik VIP", 30, 45000),
    ("month3", "3 Oylik VIP", 90, 110000),
]


def load_config() -> Config:
    token = os.getenv("BOT_TOKEN", "").strip()
    owner_raw = os.getenv("OWNER_ID", "0").strip()
    owner_id = int(owner_raw) if owner_raw.isdigit() else 0
    db_path = os.getenv("DB_PATH", os.path.join(BASE_DIR, "bot_data.db"))
    web_port = int(os.getenv("PORT", os.getenv("WEB_PORT", "8080")))
    webapp_url = (
        os.getenv("WEBAPP_URL", "").strip()
        or os.getenv("RENDER_EXTERNAL_URL", "").strip()
    )
    return Config(
        bot_token=token,
        owner_id=owner_id,
        db_path=db_path,
        web_port=web_port,
        webapp_url=webapp_url,
    )
