"""Django settings. Everything deployment-specific comes from the environment or `.env`."""

from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

# Core. SECRET_KEY has no default, so a misconfigured deployment fails at startup.
DEBUG = env.bool("DEBUG", default=False)
SECRET_KEY = env.str("SECRET_KEY")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])

INSTALLED_APPS = [
    "rest_framework",
    "planner",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Route geometry is large and repetitive, so compression shrinks responses considerably.
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
    },
]

DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}

# File-based so that every worker process shares it without extra infrastructure.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": BASE_DIR / env.str("CACHE_DIR", default=".cache"),
        "OPTIONS": {"MAX_ENTRIES": 1000},
    },
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True

# OpenStreetMap's tile servers reject requests without a Referer header, which Django's
# default policy ("same-origin") would strip.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    # The API is public, so there are no users and django.contrib.auth is not installed.
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    # Limits how hard a single client can push the shared routing server.
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": env.str("API_THROTTLE_RATE", default="60/min")},
    "EXCEPTION_HANDLER": "planner.api_errors.exception_handler",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "standard"}},
    "loggers": {
        "planner": {"handlers": ["console"], "level": env.str("LOG_LEVEL", default="INFO")},
    },
}

# Where the home page links for documentation
REPOSITORY_URL = "https://github.com/Abubakarqureshi/fuel-route-planner"

# Routing provider
OSRM_BASE_URL = env.str("OSRM_BASE_URL", default="https://router.project-osrm.org")
OSRM_TIMEOUT_SECONDS = env.float("OSRM_TIMEOUT_SECONDS", default=15.0)
ROUTE_CACHE_SECONDS = env.int("ROUTE_CACHE_SECONDS", default=24 * 60 * 60)

# Vehicle and search assumptions from the assignment
VEHICLE_RANGE_MILES = 500.0
VEHICLE_MILES_PER_GALLON = 10.0
STATION_CORRIDOR_MILES = 10.0

# Dollars that a fuel stop must save to be worth making. It steers which stops are chosen and is
# never added to the reported cost. Zero gives the lowest possible fuel cost.
FUEL_STOP_PENALTY = env.float("FUEL_STOP_PENALTY", default=1.0)
if not 0 <= FUEL_STOP_PENALTY < float("inf"):
    raise ImproperlyConfigured("FUEL_STOP_PENALTY must be zero or a positive number.")

# Bundled datasets
FUEL_PRICES_CSV = BASE_DIR / "fuel-prices-for-be-assessment.csv"
POSTAL_CODES_ZIP = BASE_DIR / "data" / "us_postal_codes.zip"
US_BOUNDARY_GEOJSON = BASE_DIR / "data" / "us_boundary.geojson"
