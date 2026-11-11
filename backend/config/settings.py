import os
import sys
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"

load_dotenv(BASE_DIR / ".env")
TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"


def env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes"}


DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-insecure-key-change-me" if DEBUG else "")
if not SECRET_KEY:
    raise RuntimeError("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false")

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "corsheaders",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if TESTING:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
elif DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
            ssl_require="localhost" not in DATABASE_URL and "127.0.0.1" not in DATABASE_URL,
        )
    }
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "TIMEOUT": 900}}

STATIC_URL = "static/"
WHITENOISE_ROOT = FRONTEND_DIST if FRONTEND_DIST.exists() else None
WHITENOISE_INDEX_FILE = True

CORS_ALLOW_HEADERS = ("accept", "content-type", "x-session-id", "x-stats-key")
CORS_ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org")
OPEN_METEO_URL = os.environ.get("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
PHOTON_URL = os.environ.get("PHOTON_URL", "https://photon.komoot.io/api/")
PHOTON_REVERSE_URL = os.environ.get("PHOTON_REVERSE_URL", "https://photon.komoot.io/reverse")
ORS_URL = os.environ.get("ORS_URL", "https://api.openrouteservice.org")
ORS_API_KEY = "" if TESTING else os.environ.get("ORS_API_KEY", "").strip()
NWS_URL = os.environ.get("NWS_URL", "https://api.weather.gov")
WEATHER_ALERTS = env_bool("WEATHER_ALERTS", True) and not TESTING
OVERPASS_URLS = [
    u.strip()
    for u in os.environ.get(
        "OVERPASS_URLS", "https://overpass-api.de/api/interpreter,https://maps.mail.ru/osm/tools/overpass/api/interpreter"
    ).split(",")
    if u.strip()
]
STOP_LOOKUPS_PER_IP_PER_HOUR = int(os.environ.get("STOP_LOOKUPS_PER_IP_PER_HOUR", "120"))

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
GROQ_API_KEY = "" if TESTING else os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "").strip() or "openai/gpt-oss-120b"
GROQ_URL = os.environ.get("GROQ_URL", "https://api.groq.com/openai/v1")
OPENROUTER_API_KEY = "" if TESTING else os.environ.get("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "").strip() or "nvidia/nemotron-3.5-super-vl:free"
OPENROUTER_URL = os.environ.get("OPENROUTER_URL", "https://openrouter.ai/api/v1")
AI_MONITORING = env_bool("AI_MONITORING", True) and not TESTING
AI_MONITORING_DAYS = int(os.environ.get("AI_MONITORING_DAYS", "30"))
AI_STATS_KEY = os.environ.get("AI_STATS_KEY", "").strip()
AI_RETRIES = int(os.environ.get("AI_RETRIES", "2"))
AI_MAX_RETRY_WAIT_S = float(os.environ.get("AI_MAX_RETRY_WAIT_S", "5"))
AI_PROVIDERS = [p.strip() for p in os.environ.get("AI_PROVIDERS", "gemini,groq,openrouter").split(",") if p.strip()]
BRIEFINGS_PER_IP_PER_HOUR = int(os.environ.get("BRIEFINGS_PER_IP_PER_HOUR", "30"))
QUESTIONS_PER_IP_PER_HOUR = int(os.environ.get("QUESTIONS_PER_IP_PER_HOUR", "20"))
PARSES_PER_IP_PER_HOUR = int(os.environ.get("PARSES_PER_IP_PER_HOUR", "60"))
UNSAVED_TRIP_TTL_HOURS = int(os.environ.get("UNSAVED_TRIP_TTL_HOURS", "24"))
HTTP_USER_AGENT = os.environ.get("HTTP_USER_AGENT", "weather-truck-routing/1.0")

TRUCK_MAX_SPEED_MPH = float(os.environ.get("TRUCK_MAX_SPEED_MPH", "65"))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "google_genai": {"level": "WARNING"},
        "httpx": {"level": "WARNING"},
    },
}
if TESTING:
    LOGGING["root"]["level"] = "CRITICAL"
