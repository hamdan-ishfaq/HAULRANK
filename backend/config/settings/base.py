from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ROOT_DIR = BASE_DIR.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
)

environ.Env.read_env(ROOT_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-insecure-change-me")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "apps.accounts",
    "apps.fleet",
    "apps.loads",
    "apps.scoring",
    "apps.assignments",
    "apps.explain",
    "apps.backhaul",
    "apps.copilot",
    "apps.weather",
    "apps.fleet_opt",
    "apps.rates",
    "apps.analytics",
    "apps.compliance",
    "apps.tracking",
    "seed",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "config.middleware.RequestTraceMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
    )
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "haulrank-local",
    }
}

_redis_url = env("REDIS_URL", default="")
if _redis_url:
    CACHES["default"] = {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": _redis_url,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "IGNORE_EXCEPTIONS": True,
            "CONNECTION_POOL_KWARGS": {
                "socket_connect_timeout": 1,
                "socket_timeout": 1,
                "retry_on_timeout": False,
            },
        },
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "EXCEPTION_HANDLER": "config.exception_handler.haulrank_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "120/min",
        "auth": "10/min",
        # per address: visitors share the demo account and the free model quota
        "copilot": "10/min",
    },
}

# Access tokens expire after 5 minutes; the frontend refreshes them with the
# refresh token. Each refresh returns a new refresh token and blacklists the
# old one, and logout blacklists the current one.
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:5173"],
)
CORS_EXPOSE_HEADERS = ["X-Request-ID"]

EIA_API_KEY = env("EIA_API_KEY", default="")
# Language model for explanations and the copilot. Groq is used when its key is set, else OpenRouter.
GROQ_API_KEY = env("GROQ_API_KEY", default="")
GROQ_MODEL = env("GROQ_MODEL", default="openai/gpt-oss-120b")
OPENROUTER_API_KEY = env("OPENROUTER_API_KEY", default="")
OPENROUTER_MODEL = env("OPENROUTER_MODEL", default="openai/gpt-4o-mini")
OPENWEATHER_API_KEY = env("OPENWEATHER_API_KEY", default="")
WEATHER_DEMO = env.bool("WEATHER_DEMO", default=False)
# Weather is never fetched inside a ranking request. Set to 1 only when a Celery
# worker runs (it refreshes missing routes in the background).
WEATHER_REFRESH_ASYNC = env.bool("WEATHER_REFRESH_ASYNC", default=False)
# Without a worker: refresh in a few background threads of the API process.
WEATHER_REFRESH_THREADS = env.bool("WEATHER_REFRESH_THREADS", default=False)

# The public demo account (seed_demo). Only it may simulate a truck driving.
DEMO_USERNAME = "demo"

# MCP server for "where is my load?" (docs/mcp.md). Off unless both are set.
HAULRANK_MCP_TOKEN = env("HAULRANK_MCP_TOKEN", default="")
HAULRANK_MCP_CARRIER = env("HAULRANK_MCP_CARRIER", default="")

# Scoring defaults
AVG_SPEED_MPH = 55.0
FALLBACK_DIESEL_USD_PER_GAL = 3.80

# Celery (optional — continuous compliance poll). Without a worker, use:
#   python manage.py poll_compliance
CELERY_BROKER_URL = _redis_url or env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default=CELERY_BROKER_URL)
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
# Fail fast when Redis is down: a ranking must not wait on the broker.
CELERY_BROKER_CONNECTION_TIMEOUT = 1
CELERY_BEAT_SCHEDULE = {
    "poll-compliance-every-15m": {
        "task": "apps.compliance.tasks.poll_compliance",
        "schedule": 900.0,  # seconds; crontab needs celery.schedules if preferred
    },
    # Truck positions are personal data: keep 30 days. Delete the beat entry
    # to stop it; the command `python manage.py prune_positions` does the same.
    "prune-truck-positions-daily": {
        "task": "apps.tracking.tasks.prune_positions",
        "schedule": 86400.0,
    },
}
