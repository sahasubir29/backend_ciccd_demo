"""
Django settings for DPACOMPASS backend.
Environment-based configuration for local and Docker deployments.
"""

import os
from pathlib import Path
from datetime import timedelta

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent

# Local: loads .env.local by default.
# Docker: Compose injects variables through env_file.
ENV_FILE = os.getenv("ENV_FILE", ".env.local")
load_dotenv(BASE_DIR / ENV_FILE, override=False)


# ---------------------------------------------------------------------
# ENVIRONMENT HELPERS
# ---------------------------------------------------------------------

def env_bool(name, default=False):
    value = os.getenv(name, str(default))
    return value.strip().lower() in ("true", "1", "yes", "on")


def env_list(name, default=""):
    value = os.getenv(name, default)
    return [
        item.strip()
        for item in value.split(",")
        if item.strip()
    ]


# ---------------------------------------------------------------------
# CORE SECURITY SETTINGS
# ---------------------------------------------------------------------

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")

if not SECRET_KEY:
    raise ValueError("DJANGO_SECRET_KEY is not configured")

DEBUG = env_bool("DJANGO_DEBUG", False)

ALLOWED_HOSTS = env_list(
    "DJANGO_ALLOWED_HOSTS",
    "localhost,127.0.0.1",
    
)

CORS_ALLOW_ALL_ORIGINS = env_bool(
    "CORS_ALLOW_ALL_ORIGINS",
    "http://localhost:8085",
    False,
)

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")

CORS_ALLOW_CREDENTIALS = True

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

CSRF_COOKIE_SECURE = env_bool("CSRF_COOKIE_SECURE", False)
SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", False)

SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", False)

if env_bool("USE_X_FORWARDED_PROTO", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# ---------------------------------------------------------------------
# APPLICATIONS
# ---------------------------------------------------------------------

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    "channels",
    "roles",
    "rest_framework",
    "users",
    "corsheaders",
    "django_extensions",
    "applications",
    "audits",
    "checklists",
    "scanner",
    "rest_framework_simplejwt.token_blacklist",
    "captcha",
    "consent",
    "dashboard.apps.DashboardConfig",
]


ASGI_APPLICATION = "config.asgi.application"
WSGI_APPLICATION = "config.wsgi.application"

ROOT_URLCONF = "config.urls"


# ---------------------------------------------------------------------
# MIDDLEWARE
# ---------------------------------------------------------------------

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# ---------------------------------------------------------------------
# TEMPLATES
# ---------------------------------------------------------------------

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


# ---------------------------------------------------------------------
# DATABASE
# ---------------------------------------------------------------------

DATABASES = {
    "default": {
        "ENGINE": os.getenv(
            "DB_ENGINE",
            "django.db.backends.postgresql",
        ),
        "NAME": os.getenv("DB_NAME", "DPACompass"),
        "USER": os.getenv("DB_USER", "postgres"),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
    }
}


# ---------------------------------------------------------------------
# PASSWORD VALIDATION
# ---------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        ),
    },
]


# ---------------------------------------------------------------------
# INTERNATIONALIZATION
# ---------------------------------------------------------------------

LANGUAGE_CODE = "en-us"

TIME_ZONE = "Asia/Kolkata"

USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------
# STATIC AND MEDIA FILES
# ---------------------------------------------------------------------

STATIC_URL = os.getenv("STATIC_URL", "/static/")
STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

MEDIA_URL = os.getenv("MEDIA_URL", "/media/")
MEDIA_ROOT = BASE_DIR / "media"


# ---------------------------------------------------------------------
# CUSTOM USER MODEL
# ---------------------------------------------------------------------

AUTH_USER_MODEL = "users.User"


# ---------------------------------------------------------------------
# REST FRAMEWORK
# ---------------------------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
}


# ---------------------------------------------------------------------
# JWT CONFIGURATION
# ---------------------------------------------------------------------

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=int(os.getenv("JWT_ACCESS_MINUTES", "60"))
    ),

    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=int(os.getenv("JWT_REFRESH_DAYS", "7"))
    ),

    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
}


# ---------------------------------------------------------------------
# EMAIL / SMTP CONFIGURATION
# ---------------------------------------------------------------------

EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.smtp.EmailBackend",
)

EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))

EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)

EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")

DEFAULT_FROM_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL",
    EMAIL_HOST_USER,
)

EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "20"))


# ---------------------------------------------------------------------
# REDIS / CELERY
# ---------------------------------------------------------------------

REDIS_URL = os.getenv(
    "REDIS_URL",
    "redis://127.0.0.1:6379/0",
)

CELERY_BROKER_URL = os.getenv(
    "CELERY_BROKER_URL",
    REDIS_URL,
)

CELERY_RESULT_BACKEND = os.getenv(
    "CELERY_RESULT_BACKEND",
    REDIS_URL,
)

CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE


# ---------------------------------------------------------------------
# DJANGO CHANNELS
# ---------------------------------------------------------------------

CHANNEL_REDIS_URL = os.getenv(
    "CHANNEL_REDIS_URL",
    REDIS_URL,
)

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [CHANNEL_REDIS_URL],
        },
    },
}


# ---------------------------------------------------------------------
# SCANNER CONFIGURATION
# ---------------------------------------------------------------------

SCANNER_ALLOW_PRIVATE_TARGETS = env_bool(
    "SCANNER_ALLOW_PRIVATE_TARGETS",
    False,
)


# ---------------------------------------------------------------------
# CAPTCHA CONFIGURATION
# ---------------------------------------------------------------------

CAPTCHA_IMAGE_SIZE = (
    int(os.getenv("CAPTCHA_IMAGE_WIDTH", "400")),
    int(os.getenv("CAPTCHA_IMAGE_HEIGHT", "100")),
)

CAPTCHA_FONT_SIZE = int(os.getenv("CAPTCHA_FONT_SIZE", "50"))
CAPTCHA_LENGTH = int(os.getenv("CAPTCHA_LENGTH", "6"))


# ---------------------------------------------------------------------
# DPACOMPASS AND EXTERNAL SERVICE URLS
# ---------------------------------------------------------------------

DPACOMPASS_BASE_URL = os.getenv(
    "DPACOMPASS_BASE_URL",
    "http://127.0.0.1:8001",
).rstrip("/")

CONSENT_MANAGEMENT_URL = os.getenv(
    "CONSENT_MANAGEMENT_URL",
    "http://127.0.0.1:8000",
).rstrip("/")

BREACH_MANAGEMENT_URL = os.getenv(
    "BREACH_MANAGEMENT_URL",
    "http://127.0.0.1:8002",
).rstrip("/")


# ---------------------------------------------------------------------
# CALLBACK SECRETS
# ---------------------------------------------------------------------

CONSENT_CALLBACK_SECRET = os.getenv(
    "CONSENT_CALLBACK_SECRET",
    "",
)

BREACH_CALLBACK_SECRET = os.getenv(
    "BREACH_CALLBACK_SECRET",
    "",
)


# ---------------------------------------------------------------------
# OLLAMA / AI CONFIGURATION
# ---------------------------------------------------------------------

OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://127.0.0.1:11434/api/generate",
)

OLLAMA_MODEL = os.getenv(
    "OLLAMA_MODEL",
    "qwen3:8b",
)

CONSENT_OLLAMA_URL = os.getenv(
    "CONSENT_OLLAMA_URL",
    "http://127.0.0.1:11434/api/generate",
)

CONSENT_OLLAMA_MODEL = os.getenv(
    "CONSENT_OLLAMA_MODEL",
    "llama3:latest",
)


# ---------------------------------------------------------------------
# DEFAULTS
# ---------------------------------------------------------------------

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
X_FRAME_OPTIONS = "DENY"