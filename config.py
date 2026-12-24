"""Application settings.

Every private value comes from environment variables (or the git-ignored .env
file). Business rules that are not secret are plain constants below.
"""
import os
import secrets
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def _flag(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _path(value):
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


# --- storage ---------------------------------------------------------------
DATABASE_PATH = _path(os.getenv("DATABASE_PATH") or "database/theatre.db")
SCHEMA_DIR = ROOT / "database" / "migrations"
FRONTEND_DIR = ROOT / "frontend"
TIMEZONE = ZoneInfo("Asia/Kolkata")

# --- accounts --------------------------------------------------------------
SUPERADMIN_EMAIL = os.getenv("SUPERADMIN_EMAIL", "")
SUPERADMIN_PASSWORD = os.getenv("SUPERADMIN_PASSWORD", "")
MIN_PASSWORD_LENGTH = 8
SESSION_HOURS = 12
DEMO_DATA = _flag("DEMO_DATA")
DEMO_CUSTOMER_EMAIL = os.getenv("DEMO_CUSTOMER_EMAIL", "").strip().lower()      # created with the demo data
DEMO_CUSTOMER_PASSWORD = os.getenv("DEMO_CUSTOMER_PASSWORD", "")
DEMO_OWNER_EMAIL = os.getenv("DEMO_OWNER_EMAIL", "").strip().lower()
DEMO_OWNER_PASSWORD = os.getenv("DEMO_OWNER_PASSWORD", "")

# --- booking rules ---------------------------------------------------------
SEAT_LOCK_SECONDS = 5 * 60
MAX_SEATS_PER_BOOKING = 10
BOOKING_CLOSES_MINUTES = 5          # stop selling this long before the show
TURNAROUND_MINUTES = 20             # cleaning gap between shows on one screen
SEAT_CATEGORIES = ("Silver", "Gold", "Premium", "Accessible")
SCREEN_FORMATS = ("2D", "3D", "Premium 2D", "Premium 3D")
LANGUAGES = ("English", "Kannada", "Hindi", "Telugu", "Tamil", "Malayalam")
SPOTLIGHT = "Darshan"                # home page season: every film with this actor
CITIES = {                          # name: (latitude, longitude)
    "Bengaluru": (12.9716, 77.5946),
    "Mysuru": (12.2958, 76.6394),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Mumbai": (19.0760, 72.8777),
    "Pune": (18.5204, 73.8567),
    "Delhi": (28.6139, 77.2090),
}

# --- charges (integer paise and whole percentages) -------------------------
# Confirm the current rates with an accountant before selling real tickets.
CONVENIENCE_FEE_PER_TICKET = 2500
TICKET_TAX_THRESHOLD = 10000        # tickets up to Rs 100 use the lower rate
TICKET_TAX_LOW = 5
TICKET_TAX_HIGH = 18
FOOD_TAX = 5
FEE_TAX = 18

# --- TMDB ------------------------------------------------------------------
TMDB_ACCESS_TOKEN = os.getenv("TMDB_ACCESS_TOKEN", "").strip()
TMDB_CACHE_SECONDS = 6 * 3600

# --- payments --------------------------------------------------------------
_key = os.getenv("RAZORPAY_KEY_ID", "").strip()
RAZORPAY_KEY_ID = "" if "placeholder" in _key else _key
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
ALLOW_LIVE_PAYMENTS = _flag("ALLOW_LIVE_PAYMENTS")
ENABLE_PAYMENT_SIMULATOR = _flag("ENABLE_PAYMENT_SIMULATOR")
WEBHOOK_PORT = int(os.getenv("WEBHOOK_PORT") or 8600)

# --- email -----------------------------------------------------------------
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT") or 587)
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "").strip() or SMTP_USER


def app_secret() -> bytes:
    """Secret that signs QR tickets: APP_SECRET, or a generated local file."""
    value = os.getenv("APP_SECRET", "").strip()
    if value:
        return value.encode()
    path = ROOT / "database" / ".app_secret"
    if not path.exists():
        try:
            with open(path, "x", encoding="ascii") as handle:
                handle.write(secrets.token_hex(32))
        except FileExistsError:     # another process created it first
            pass
    return path.read_text(encoding="ascii").strip().encode()
