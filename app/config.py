import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

APP_DIR = Path(__file__).resolve().parent
MEDIA_DIR = Path(os.environ.get("MEDIA_DIR", ROOT / "media"))
MEDIA_DIR.mkdir(parents=True, exist_ok=True)

DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
DB_USER = os.environ.get("DB_USER", "nutthawut10")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
DB_NAME = os.environ.get("DB_NAME", "shopee_affiliate")

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://127.0.0.1:8010").rstrip("/")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "nutthawut@nutthawut.dev")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
ADMIN_NAME = os.environ.get("ADMIN_NAME", "ณัฐวุฒิ มีกล้า")
DEMO_EMAIL = os.environ.get("DEMO_EMAIL", "demo@pakklip.app")
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "pakklip-demo")
USD_THB = float(os.environ.get("USD_THB", "35"))

PLAN_QUOTA = {"free": 8, "pro": 80, "agency": 400}
PLAN_LABEL = {"free": "ทดลองใช้", "pro": "Creator", "agency": "Agency"}

ASPECTS = {
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
    "16:9": (1920, 1080),
}

BLOCKED_TERMS = ("พนันออนไลน์", "ยาเสพติด", "ขายปืน", "สล็อตแตก")
