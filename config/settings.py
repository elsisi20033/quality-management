"""Django settings. Production values come from environment variables (see docs/DOCKER.md)."""

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .proxies import own_networks

BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
DEV_KEY = 'dev-only-insecure-key-change-me'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY') or DEV_KEY

# SECURITY WARNING: don't run with debug turned on in production!
# Off unless asked for; on by itself only for `manage.py ...` on a developer's machine (no secret key set at all).
DEBUG = os.environ.get('DJANGO_DEBUG', '1' if SECRET_KEY == DEV_KEY and 'manage.py' in sys.argv[0] else '0') == '1'
if SECRET_KEY == DEV_KEY and (not DEBUG or any(a.startswith(('0.0.0.0', '[::]', '0:')) for a in sys.argv)):
    raise ImproperlyConfigured('DJANGO_SECRET_KEY is not set (for other devices on the network: ./run-lan.sh)')

ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')


INSTALLED_APPS = [
    'quality',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'axes',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'quality.middleware.SecureCookies',
    'quality.middleware.PublicHostGuard',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'quality.middleware.SmallUntilSignedIn',
    'quality.middleware.SavedBySamePerson',
    'django.contrib.auth.middleware.LoginRequiredMiddleware',
    'quality.middleware.SlidingSession',
    'quality.audit.AuditMiddleware',
    'quality.middleware.ForcePasswordChange',
    'quality.presence.PresenceMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'quality.security.SecurityGuard',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'axes.middleware.AxesMiddleware',
    'quality.page_memo.ReadsOnce',   # last: only around the page itself, not the work of the middleware above
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'quality.permissions.context',
                'quality.tracking.context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database

if os.environ.get('DJANGO_DB_ENGINE', 'sqlite') == 'postgresql':
    # Docker / production: PostgreSQL (see docker-compose.yml)
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('POSTGRES_DB', 'quality'),
            'USER': os.environ.get('POSTGRES_USER', 'quality'),
            'PASSWORD': os.environ.get('POSTGRES_PASSWORD', ''),
            'HOST': os.environ.get('POSTGRES_HOST', 'localhost'),
            'PORT': os.environ.get('POSTGRES_PORT', '5432'),
            'CONN_MAX_AGE': 60,
            'CONN_HEALTH_CHECKS': True,
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.environ.get('DJANGO_DB_PATH', BASE_DIR / 'db.sqlite3'),
            # several gunicorn workers: WAL + immediate transactions avoid "database is locked"
            'OPTIONS': {'init_command': 'PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;',
                        'transaction_mode': 'IMMEDIATE', 'timeout': 20},
        }
    }


# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': f'django.contrib.auth.password_validation.{name}'}
    for name in ('UserAttributeSimilarityValidator', 'MinimumLengthValidator',
                 'CommonPasswordValidator', 'NumericPasswordValidator')
]


# Internationalization

LANGUAGE_CODE = 'ar'

TIME_ZONE = 'Africa/Cairo'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)

STATIC_URL = 'static/'

# Default primary key field type

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = 'login'
SESSION_COOKIE_AGE = 60 * 60 * 12  # signed out after 12h without using the app (quality.middleware.SlidingSession)
FORMAT_MODULE_PATH = ["config.formats"]

# Uploaded photos (stored on the server's disk; DB keeps the path)
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("DJANGO_MEDIA_ROOT", BASE_DIR / "media"))
# behind nginx: Django checks permission, nginx sends the file (internal location, see deploy/nginx/default.conf)
MEDIA_ACCEL_PREFIX = os.environ.get("DJANGO_MEDIA_ACCEL_PREFIX", "")
# a full evaluation posts 3 fields per item plus photos
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000
DATA_UPLOAD_MAX_NUMBER_FILES = 500
# nginx sends the photos as another user than the app: new folders and photos must be readable by it whatever
# the process umask is (a folder created as 700 made every photo in it answer 403)
FILE_UPLOAD_PERMISSIONS = 0o644
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o755


# ---------- production / Tailscale Funnel ----------
# Static files served by WhiteNoise straight from the app folders (no collectstatic step needed)
WHITENOISE_USE_FINDERS = True
WHITENOISE_MIMETYPES = {".webmanifest": "application/manifest+json"}
STATIC_ROOT = BASE_DIR / "staticfiles"

# Public HTTPS address(es) behind Tailscale Funnel, e.g. https://host.tailnet.ts.net:8443
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]
# Host names that are reachable from the internet: Django admin is blocked there (tailnet/LAN only)
PUBLIC_HOSTS = [h for h in os.environ.get("DJANGO_PUBLIC_HOSTS", "").split(",") if h]

AUTHENTICATION_BACKENDS = [
    "quality.login_limit.LoginLimit",             # guessing from many addresses, or on many accounts
    "axes.backends.AxesStandaloneBackend",        # login lockout after repeated failures
    "django.contrib.auth.backends.ModelBackend",
]
AXES_FAILURE_LIMIT = 5                    # wrong passwords before lockout
AXES_COOLOFF_TIME = 0.25                  # hours (15 minutes)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False   # "wait 15 minutes" means 15 minutes, even if they keep trying
AXES_LOCKOUT_TEMPLATE = "quality/locked.html"
# Our own proxies (Funnel/serve on loopback, nginx and the Docker gateway on the Docker network): only addresses
# they add to X-Forwarded-For are believed (quality.security.client_ip); login lockout uses the same address
# «docker» (docker-compose.yml) = the container's own network, so a visitor on another 172.x network isn't believed.
_proxies = os.environ.get("DJANGO_TRUSTED_PROXIES", "")
TRUSTED_PROXIES = ["127.0.0.0/8", "::1/128", *(own_networks() if _proxies == "docker" else
                                               [n for n in _proxies.split(",") if n.strip()])]
AXES_CLIENT_IP_CALLABLE = "quality.security.client_ip"

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False
CSRF_FAILURE_VIEW = "quality.csrf_failure.csrf_failure"   # an old page or a double tap on «دخول»
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"},
                 # keeps each fault for the page «الأخطاء» and tells the system admins (quality/errors/)
                 "errors": {"class": "config.error_log.KeepErrors", "level": "ERROR"}},
    "loggers": {# a page that broke (500): without this nothing is written about it when DEBUG is off
                "django.request": {"handlers": ["console", "errors"], "level": "ERROR", "propagate": False},
                "quality": {"handlers": ["console", "errors"], "level": "WARNING"},
                "django.security": {"handlers": ["console"], "level": "WARNING"},
                "axes": {"handlers": ["console"], "level": "WARNING"}},
}

# Public address used in shared invitations (WhatsApp); falls back to the first trusted HTTPS origin
PUBLIC_URL = os.environ.get("DJANGO_PUBLIC_URL") or (CSRF_TRUSTED_ORIGINS[0] + "/" if CSRF_TRUSTED_ORIGINS else "")
MCP_ISSUER = os.environ.get("MCP_ISSUER", "").rstrip("/")  # public origin for the remote MCP (default: first https CSRF origin)

# The weekly maintenance reminder goes out on the first request from Thursday (quality/reminders.py).
# Off while running tests, so a test run on a Thursday doesn't get extra notifications.
REMINDERS_ENABLED = "test" not in sys.argv[1:2]
EXPORT_THREADS = REMINDERS_ENABLED   # background PDF / Excel (quality/exports/); tests make them with work_now()
GEOIP_DOWNLOAD = REMINDERS_ENABLED   # the country database for «سجل الدخول» (quality/geo.py); not while testing

# Passwords are turned into something that can't be turned back, slowly on purpose. The tests make thousands of accounts:
# a quick way for them only, or they spend most of their time on it.
if "test" in sys.argv[1:2]:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Shifts and location tracking (quality/tracking.py)
LOCATION_KEEP_DAYS = int(os.environ.get("LOCATION_KEEP_DAYS", "90"))   # older locations are deleted
SHIFT_MAX_HOURS = 14          # a shift left open longer is closed by the system
LOCATION_EVERY_SECONDS = 180  # how often an open app sends its location during a shift
