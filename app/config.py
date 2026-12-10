import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / "app"
DB_PATH = BASE_DIR / "ahle_kitab.db"
STATIC_DIR = APP_DIR / "static"
UPLOAD_DIR = STATIC_DIR / "uploads"
TEMPLATES_DIR = APP_DIR / "templates"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

_raw_admin_path = (os.getenv("ADMIN_PATH", "/curator-desk") or "/curator-desk").strip()
ADMIN_PATH = "/" + _raw_admin_path.strip("/")
if ADMIN_PATH == "/":
    ADMIN_PATH = "/curator-desk"

SECRET_KEY = os.getenv("SECRET_KEY", "ahle-kitab-warm-literary-secret-key-2026")

ADMIN_SESSION_COOKIE = "ak_curator_sid"
ADMIN_LOGIN_CSRF_COOKIE = "ak_login_csrf"
ADMIN_SESSION_IDLE_MINUTES = int(os.getenv("ADMIN_SESSION_IDLE_MINUTES", "30"))
ADMIN_SESSION_MAX_HOURS = int(os.getenv("ADMIN_SESSION_MAX_HOURS", "8"))
ADMIN_MAX_FAILED_ATTEMPTS = int(os.getenv("ADMIN_MAX_FAILED_ATTEMPTS", "5"))
ADMIN_LOCKOUT_WINDOW_MINUTES = int(os.getenv("ADMIN_LOCKOUT_WINDOW_MINUTES", "15"))
ADMIN_MIN_PASSWORD_LENGTH = 12

FREE_SHIPPING_THRESHOLD = 1500
SHIPPING_RATES = {
    "dhaka": 60,
    "outside": 110,
}

# Promo codes: type = "percent" (0.10 = 10%) or "flat" (BDT)
PROMO_CODES = {
    "KITAB10": {"type": "percent", "value": 0.10, "label_en": "10% Reader's Welcome", "label_bn": "১০% পাঠক ছাড়"},
    "READER15": {"type": "percent", "value": 0.15, "label_en": "15% Literary Circle", "label_bn": "১৫% সাহিত্য চক্র ছাড়"},
    "BOI100": {"type": "flat", "value": 100, "label_en": "৳100 Off Your Shelf", "label_bn": "৳১০০ সরাসরি ছাড়"},
}

# Artisanal clothbound book cover palettes (used when a book uses typographic cover art)
COVER_PALETTES = {
    "oxblood": {
        "label": "Oxblood Clothbound",
        "bg_from": "#64201A",
        "bg_to": "#3B110E",
        "accent": "#DFBC75",
        "text": "#FAF4E8",
        "muted": "#E7CFB8",
        "motif": "arch",
    },
    "emerald": {
        "label": "Library Emerald",
        "bg_from": "#1D4032",
        "bg_to": "#10251D",
        "accent": "#D8B36A",
        "text": "#F8F4EA",
        "muted": "#C9DBD1",
        "motif": "diamond",
    },
    "indigo": {
        "label": "Midnight Ink",
        "bg_from": "#1E2F4A",
        "bg_to": "#101A2B",
        "accent": "#E2C17B",
        "text": "#F7F3EA",
        "muted": "#C8D3E4",
        "motif": "star",
    },
    "ochre": {
        "label": "Tuscan Ochre",
        "bg_from": "#8F5922",
        "bg_to": "#5D3711",
        "accent": "#F2D9A2",
        "text": "#FBF5E8",
        "muted": "#EDD7B4",
        "motif": "frame",
    },
    "parchment": {
        "label": "Ivory Folio",
        "bg_from": "#EFE5D2",
        "bg_to": "#E1D2B8",
        "accent": "#7A2822",
        "text": "#1E1915",
        "muted": "#5C5146",
        "motif": "classic",
    },
    "plum": {
        "label": "Mulberry Velvet",
        "bg_from": "#462338",
        "bg_to": "#28121F",
        "accent": "#E5BC96",
        "text": "#FAF3EC",
        "muted": "#DEC5D3",
        "motif": "arch",
    },
    "teal": {
        "label": "Mughal Teal",
        "bg_from": "#1A474B",
        "bg_to": "#0E2B2E",
        "accent": "#DFBC73",
        "text": "#F7F3EB",
        "muted": "#C4DCDF",
        "motif": "star",
    },
    "espresso": {
        "label": "Walnut Leather",
        "bg_from": "#36271E",
        "bg_to": "#1E1510",
        "accent": "#D4A359",
        "text": "#F7EFE3",
        "muted": "#D6C5B2",
        "motif": "diamond",
    },
}

ORDER_STATUSES = ["Pending", "Confirmed", "Shipped", "Delivered", "Cancelled"]
