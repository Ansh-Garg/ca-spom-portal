"""
Centralized application & brand configuration.
Loads optional .env file from project root without external dependencies.
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv():
    env_path = os.path.join(BASE_DIR, ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


_load_dotenv()

# Brand & Site Identity (single-source-of-truth)
BRAND_NAME = os.environ.get("BRAND_NAME", "PrepLedger").strip() or "PrepLedger"
BRAND_DESCRIPTOR = os.environ.get("BRAND_DESCRIPTOR", "CA Final SPOM practice and mocks").strip()
SUPPORT_EMAIL = os.environ.get("SUPPORT_EMAIL", "[support@yourdomain.com]").strip()
SITE_URL = os.environ.get("SITE_URL", "https://ca-spom-portal.onrender.com").strip().rstrip("/")

# Server & Database
PORT = int(os.environ.get("PORT", 8080))
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DIRECT_DATABASE_URL = os.environ.get("DIRECT_DATABASE_URL", "").strip() or DATABASE_URL
IS_POSTGRES = DATABASE_URL.startswith("postgres://") or DATABASE_URL.startswith("postgresql://")

# Auth & Security
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
ADMIN_EMAILS = [e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()]
ADMIN_BOOTSTRAP_TOKEN = os.environ.get("ADMIN_BOOTSTRAP_TOKEN", "").strip()
ADMIN_SESSION_IDLE_MINUTES = max(5, int(os.environ.get("ADMIN_SESSION_IDLE_MINUTES", "480") or "480"))
ADMIN_SESSION_ABSOLUTE_HOURS = max(1, int(os.environ.get("ADMIN_SESSION_ABSOLUTE_HOURS", "168") or "168"))
TRUSTED_PROXY_HOPS = max(0, int(os.environ.get("TRUSTED_PROXY_HOPS", "1" if os.environ.get("RENDER", "").lower() == "true" else "0") or "0"))
SESSION_COOKIE_NAME = "pl_session"
CSRF_COOKIE_NAME = "pl_csrf"
LEGAL_DRAFT = os.environ.get("LEGAL_DRAFT", "true").strip().lower() in ("1", "true", "yes")
ENABLE_SUBJECT_MODEL = os.environ.get("ENABLE_SUBJECT_MODEL", "true").strip().lower() in ("1", "true", "yes")
IS_PRODUCTION = os.environ.get("RENDER", "").lower() == "true" or SITE_URL.startswith("https://")
