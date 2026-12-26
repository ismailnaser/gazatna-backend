import os
from datetime import timedelta
from pathlib import Path

from decouple import config

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# بيئة التشغيل: local (افتراضي) أو production
# ---------------------------------------------------------------------------
# محلياً: لا تحتاج تعيين شي — SQLite + DEBUG=True
#
# على cPanel (السيرفر):
#   cPanel → Software → Setup Python App → Edit → Environment variables
#
#   DJANGO_ENV=production
#   DB_NAME=...
#   DB_USER=...
#   DB_PASSWORD=...
#   DB_HOST=localhost
#   SECRET_KEY=...
#   CORS_ALLOWED_ORIGINS=https://gzs.edu.ps,https://www.gzs.edu.ps
#   FORCE_SCRIPT_NAME=/backend   # إذا Python App على gzs.edu.ps/backend
# ---------------------------------------------------------------------------

DJANGO_ENV = os.environ.get("DJANGO_ENV", "local").strip().lower()
IS_PRODUCTION = DJANGO_ENV in ("production", "prod")

# When Passenger is mounted at a subpath (e.g. https://gzs.edu.ps/backend/):
# set FORCE_SCRIPT_NAME=/backend in Setup Python App → Environment variables.
_FORCE_SCRIPT = os.environ.get("FORCE_SCRIPT_NAME", "").strip().rstrip("/")
if _FORCE_SCRIPT and not _FORCE_SCRIPT.startswith("/"):
    _FORCE_SCRIPT = "/" + _FORCE_SCRIPT
FORCE_SCRIPT_NAME = _FORCE_SCRIPT or None

# Never enable DEBUG on production — use logging instead.
DEBUG = not IS_PRODUCTION

SECRET_KEY = config("SECRET_KEY", default="django-insecure-ghazatna-dev-key-change-in-production")
if IS_PRODUCTION and SECRET_KEY.startswith("django-insecure-"):
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured(
        "SECRET_KEY must be set to a secure random value in production (DJANGO_ENV=production)."
    )

INSTALLED_APPS = [
    "config.apps.ProjectConfig",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "accounts",
    "academics",
    "staff",
    "assignments",
    "finance",
    "content",
    # ORM queryset cache + file_cache (see CACHEOPS_* settings below).
    "cacheops",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.DecodePathInfoMiddleware",
    # Serve admin CSS/JS in production (DEBUG=False) on cPanel/Passenger.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "config.middleware.ApiTrailingSlashMiddleware",
    "config.middleware.AdminLoginRateLimitMiddleware",
    "config.middleware.CookieAuthOriginMiddleware",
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

if IS_PRODUCTION:
    raw_hosts = config(
        "ALLOWED_HOSTS",
        default="gzs.edu.ps,www.gzs.edu.ps,django.gzs.edu.ps,www.django.gzs.edu.ps",
    )
    ALLOWED_HOSTS = [h.strip() for h in raw_hosts.split(",") if h.strip()]
    # Reject wildcard in production — it disables Host header protection.
    if not ALLOWED_HOSTS or ALLOWED_HOSTS == ["*"]:
        raise RuntimeError(
            "ALLOWED_HOSTS must list explicit hosts in production "
            "(e.g. gzs.edu.ps,django.gzs.edu.ps). Wildcard '*' is not allowed."
        )

    def _required_env(name: str) -> str:
        value = os.environ.get(name, "").strip()
        if not value:
            raise RuntimeError(
                f"Missing required environment variable {name}. "
                "Set it in Setup Python App → Environment variables, then Restart."
            )
        return value

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": _required_env("DB_NAME"),
            "USER": _required_env("DB_USER"),
            "PASSWORD": _required_env("DB_PASSWORD"),
            "HOST": _required_env("DB_HOST"),
            "PORT": os.environ.get("DB_PORT", "3306"),
            # Close after each request — persistent connections + Passenger workers
            # leak slots and can push CloudLinux NPROC over the cap.
            "CONN_MAX_AGE": 0,
            "OPTIONS": {
                "charset": "utf8mb4",
                "connect_timeout": 8,
                "init_command": (
                    "SET sql_mode='STRICT_TRANS_TABLES', "
                    "NAMES 'utf8mb4' COLLATE 'utf8mb4_unicode_ci'"
                ),
            },
        }
    }
    CORS_ALLOWED_ORIGINS = [
        o.strip()
        for o in config(
            "CORS_ALLOWED_ORIGINS",
            default="https://gzs.edu.ps,https://www.gzs.edu.ps",
        ).split(",")
        if o.strip()
    ]
    CSRF_TRUSTED_ORIGINS = [
        o.strip()
        for o in config(
            "CSRF_TRUSTED_ORIGINS",
            default="https://gzs.edu.ps,https://www.gzs.edu.ps",
        ).split(",")
        if o.strip()
    ]
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=True, cast=bool)
    SECURE_HSTS_SECONDS = 31_536_000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
else:
    ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",")
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
    CORS_ALLOWED_ORIGINS = config(
        "CORS_ALLOWED_ORIGINS",
        default="http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000,http://127.0.0.1:3001",
    ).split(",")
    CORS_ALLOW_ALL_ORIGINS = True

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ar"
TIME_ZONE = "Asia/Gaza"
USE_I18N = True
USE_TZ = True

_prefix = FORCE_SCRIPT_NAME or ""
STATIC_URL = f"{_prefix}/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = f"{_prefix}/media/"
MEDIA_ROOT = BASE_DIR / "media"
# Cap uploads to reduce DoS risk on shared hosting (25 MB per request).
DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# WhiteNoise middleware serves STATIC_ROOT. Avoid Compressed* storage on cPanel:
# collectstatic uses ThreadPoolExecutor and hits "can't start new thread".
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

if FORCE_SCRIPT_NAME:
    # Keep admin/session cookies scoped to the mounted path on shared hosting.
    SESSION_COOKIE_PATH = f"{FORCE_SCRIPT_NAME}/"
    CSRF_COOKIE_PATH = f"{FORCE_SCRIPT_NAME}/"

# Ensure writable dirs exist on cPanel (avoids 500 from cache/file backends)
(BASE_DIR / "cache").mkdir(exist_ok=True)
(BASE_DIR / "logs").mkdir(exist_ok=True)
(BASE_DIR / "media").mkdir(exist_ok=True)

# ---------------------------------------------------------------------------
# Caches
# ---------------------------------------------------------------------------
# default  → small file cache for API response payloads (may cull under pressure)
# throttle → durable counters for login / public-post / admin-login rate limits
#            Prefer Redis when available; otherwise DatabaseCache (shared across
#            all Passenger workers, immune to the 400-entry file cull).
# ---------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND": "config.cache.ResilientFileBasedCache",
        "LOCATION": BASE_DIR / "cache",
        "TIMEOUT": 300,
        "OPTIONS": {"MAX_ENTRIES": 400},
    },
}

_THROTTLE_REDIS = (
    os.environ.get("THROTTLE_REDIS", "").strip()
    or os.environ.get("CACHEOPS_REDIS", "").strip()
    or os.environ.get("REDIS_URL", "").strip()
)
if _THROTTLE_REDIS:
    CACHES["throttle"] = {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": _THROTTLE_REDIS,
        "TIMEOUT": 3600,
        "KEY_PREFIX": "ghazatna_throttle",
    }
else:
    CACHES["throttle"] = {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "ghazatna_throttle_cache",
        "TIMEOUT": 3600,
        "OPTIONS": {
            # Keep many counters; this table is tiny (key + value + expires).
            "MAX_ENTRIES": 10000,
            "CULL_FREQUENCY": 4,
        },
    }

THROTTLE_CACHE_TABLE = "ghazatna_throttle_cache"

# ---------------------------------------------------------------------------
# django-cacheops (https://github.com/Suor/django-cacheops)
# ---------------------------------------------------------------------------
# - file_cache: works without Redis (safe on shared hosting).
# - ORM auto-cache: enable by setting CACHEOPS_REDIS or REDIS_URL, e.g.
#     CACHEOPS_REDIS=redis://127.0.0.1:6379/1
#   then Restart the Python App.
# ---------------------------------------------------------------------------
_CACHEOPS_DIR = BASE_DIR / "cache" / "cacheops"
_CACHEOPS_DIR.mkdir(parents=True, exist_ok=True)
FILE_CACHE_DIR = str(_CACHEOPS_DIR)
FILE_CACHE_TIMEOUT = 60 * 60

_CACHEOPS_REDIS = (
    os.environ.get("CACHEOPS_REDIS", "").strip()
    or os.environ.get("REDIS_URL", "").strip()
)
CACHEOPS_DEGRADE_ON_FAILURE = True
# Keep enabled so file_cache decorators work even without Redis.
CACHEOPS_ENABLED = True
CACHEOPS_DEFAULTS = {"timeout": 60 * 15}

if _CACHEOPS_REDIS:
    CACHEOPS_REDIS = _CACHEOPS_REDIS
    # Prefer app-scoped profiles — avoid '*.*' with non-empty ops (README).
    CACHEOPS = {
        "content.sitesettings": {"ops": "all", "timeout": 60 * 30},
        "content.newsitem": {"ops": ("fetch", "get"), "timeout": 60 * 10},
        "content.program": {"ops": "all", "timeout": 60 * 30},
        "content.schoolstat": {"ops": "all", "timeout": 60 * 30},
        "content.schoolvalue": {"ops": "all", "timeout": 60 * 30},
        "academics.grade": {"ops": "all", "timeout": 60 * 30},
        "academics.schoolclass": {"ops": ("fetch", "get"), "timeout": 60 * 15},
        "academics.subject": {"ops": "all", "timeout": 60 * 30},
        "academics.academicyear": {"ops": "all", "timeout": 60 * 30},
        "academics.academicterm": {"ops": ("fetch", "get"), "timeout": 60 * 15},
        "academics.gradeschemetemplate": {"ops": "all", "timeout": 60 * 30},
        "staff.stafftype": {"ops": "all", "timeout": 60 * 60},
        "staff.teacherprofile": {"ops": ("fetch", "get"), "timeout": 60 * 10},
        "accounts.user": {"ops": "get", "timeout": 60 * 15, "local_get": True},
    }
else:
    # No Redis: skip ORM auto-cache; file_cache still active via CACHEOPS_ENABLED.
    CACHEOPS_REDIS = {}
    CACHEOPS = {}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[{asctime}] {levelname} {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "file": {
            "class": "logging.FileHandler",
            "filename": str(BASE_DIR / "logs" / "django.log"),
            "formatter": "verbose",
        },
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["file", "console"],
        "level": "INFO",
    },
    "loggers": {
        "django.request": {
            "handlers": ["file", "console"],
            "level": "ERROR",
            "propagate": False,
        },
        "django.security": {
            "handlers": ["file", "console"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.CookieJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/min",
        "user": "300/min",
        # Slightly stricter login window; durable throttle cache backs this.
        "login": "10/min",
        "login_hourly": "40/hour",
        "public_post": "10/min",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=2),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "USER_AUTHENTICATION_RULE": "accounts.views.user_authentication_rule",
}

CORS_ALLOW_CREDENTIALS = True
