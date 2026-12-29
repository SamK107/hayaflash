"""
Shared Django settings for HayaFlash.

Environment-specific values live in dev.py, staging.py, and prod.py.
Select the module with DJANGO_SETTINGS_MODULE (see .env.example).
"""

from __future__ import annotations

import os
from datetime import timedelta
from importlib.util import find_spec
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from ._team_alerts import parse_email_list


BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env", override=False)

# Canonical environment label: dev | staging | prod (legacy: ENV)
ENVIRONMENT = (
    os.environ.get("ENVIRONMENT", os.environ.get("ENV", "dev")).strip().lower()
)


def require_env(var: str) -> str:
    value = os.environ.get(var)
    if not value:
        raise ImproperlyConfigured(f"Missing required env var: {var}")
    return value


if ENVIRONMENT in ("staging", "prod"):
    SECRET_KEY = require_env("SECRET_KEY").strip()
else:
    SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    # F-109 : le jeton des liens privés (/partenaires/d/<jeton>/) ne doit jamais figurer dans un journal.
    "filters": {
        "mask_private_tokens": {"()": "core.logging_mask.MaskPrivateTokensFilter"},
    },
    "formatters": {
        "verbose": {
            "format": "{levelname} {asctime} {module} {process:d} {message}",
            "style": "{",
        },
        "simple": {
            "format": "{levelname} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
            "filters": ["mask_private_tokens"],
        },
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "celery": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "accounts": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
        "orders": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
        "flash_sales": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
        "delivery": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
    },
}

# -----------------------------------------------------------------------------
# Cache (OTP, rate limits): LocMem in dev by default; Redis when REDIS_URL is set.
# Staging/production should set REDIS_URL so all workers share OTP state (required
# for multi-process / multi-node). Without Redis, LocMem is per-process only.
# -----------------------------------------------------------------------------
REDIS_URL = (os.environ.get("REDIS_URL") or "").strip()
if REDIS_URL:
    if find_spec("django_redis") is None:
        raise ImproperlyConfigured(
            "REDIS_URL is set but django-redis is not installed. "
            "Install django-redis or unset REDIS_URL to use LocMemCache."
        )
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
            },
        },
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "unique-snowflake",
        },
    }


def _csv(name: str, default: str = "") -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _trailing_slash(url: str) -> str:
    return url if url.endswith("/") else f"{url}/"


def _env_bool(name: str, *, default: str = "false") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _conn_max_age() -> int:
    try:
        return int(os.environ.get("DB_CONN_MAX_AGE", "60"))
    except ValueError as exc:
        raise ImproperlyConfigured("DB_CONN_MAX_AGE must be an integer.") from exc


# Default False at import time; dev settings module forces True after import.
DEBUG = _env_bool("DEBUG", default="false")

# Prix barre + mention « Prix promo » sur les pages clientes (/f/<slug>/ et
# /order/). Affichage seulement : le prix facture est toujours celui de la vente.
# Mettre a false pour revenir a l'affichage du seul prix applique.
HAYAFLASH_PROMO_DISPLAY = _env_bool("HAYAFLASH_PROMO_DISPLAY", default="true")
# Marché : si vrai, seules les boutiques vérifiées (trust_level >= 1) y sont listées. Défaut faux : inchangé.
MARKET_REQUIRE_VERIFIED = _env_bool("MARKET_REQUIRE_VERIFIED", default="false")

# Module Distrib (grossistes / revendeurs, docs/specs/SPEC_03_DISTRIB_V1.md §7).
# Coupe par defaut : URLs /distrib/ en 404, aucun bandeau, aucun suivi. Les produits
# deja importes restent des produits normaux des boutiques.
DISTRIB_ENABLED = _env_bool("DISTRIB_ENABLED", default="false")
# Lot A (26/12) : bareme de commission vente par vente (boutiques maison a 0, petit
# minimum, plus d'essai par defaut) et note de la cliente sur la carte du grossiste.
# Coupes par defaut ; sans effet si DISTRIB_ENABLED est faux.
DISTRIB_COMMISSION_V2_ENABLED = _env_bool("DISTRIB_COMMISSION_V2_ENABLED", default="false")
DISTRIB_CLIENT_NOTE_ENABLED = _env_bool("DISTRIB_CLIENT_NOTE_ENABLED", default="false")

# Confirmation de la commande par la cliente (docs/specs/SPEC_06_CONFIRMATION_CLIENTE_NUMEROS.md).
# Coupee par defaut : aucun jeton, aucune page /c/, aucun bouton, aucune interface du numero de
# paiement. AUTO_CANCEL (D4) : a l'echeance, annuler la commande et rendre le stock.
CLIENT_CONFIRMATION_ENABLED = _env_bool("CLIENT_CONFIRMATION_ENABLED", default="false")
CLIENT_CONFIRMATION_AUTO_CANCEL = _env_bool("CLIENT_CONFIRMATION_AUTO_CANCEL", default="false")


# Plages d'ouverture du marche (docs/specs/LOT_B_SPEC.md § 6.1), reglables dans
# l'admin. Coupe par defaut : aucune restriction d'horaire.
HAYAFLASH_MARKET_WINDOWS_ENABLED = _env_bool("HAYAFLASH_MARKET_WINDOWS_ENABLED", default="false")


# Creation d'une vente sans rien rediger (docs/specs/LOT_B_SPEC.md) : nouvel ecran
# et description qui suit les produits. Coupe par defaut : ecran actuel.
HAYAFLASH_ASSISTED_SALE = _env_bool("HAYAFLASH_ASSISTED_SALE", default="false")

# Accroche de vente et ligne de produits (docs/specs/LOT_F_SPEC.md). Coupe par
# defaut ; sans effet si HAYAFLASH_ASSISTED_SALE est faux.
HAYAFLASH_HEADLINES = _env_bool("HAYAFLASH_HEADLINES", default="false")

# Nom de produit sans ecrire (docs/specs/LOT_E_SPEC.md) : ecran « Nouveau produit »
# et Publication rapide en mode simple. Coupe par defaut : ecrans actuels.
HAYAFLASH_SIMPLE_PRODUCT = _env_bool("HAYAFLASH_SIMPLE_PRODUCT", default="false")


def postgresql_database(*, conn_max_age: int) -> dict[str, dict]:
    """
    Build ``DATABASES`` using DB_* variables only (no DATABASE_URL).
    Used when DATABASE_URL is unset and ENVIRONMENT is staging or prod,
    or when dev explicitly configures DB_* without DATABASE_URL (optional).
    """
    required = ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST")
    missing = [k for k in required if not (os.environ.get(k) or "").strip()]
    if missing:
        raise ImproperlyConfigured(
            "PostgreSQL via DB_* requires: "
            + ", ".join(missing)
            + ". Set DATABASE_URL or all DB_* variables."
        )
    return {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["DB_NAME"].strip(),
            "USER": os.environ["DB_USER"].strip(),
            "PASSWORD": os.environ["DB_PASSWORD"],
            "HOST": os.environ["DB_HOST"].strip(),
            "PORT": (os.environ.get("DB_PORT") or "5432").strip(),
            "CONN_MAX_AGE": conn_max_age,
        }
    }


def resolve_databases() -> dict[str, dict]:
    """
    Resolve ``DATABASES``: DATABASE_URL wins; dev defaults to SQLite;
    staging/prod require PostgreSQL (URL or DB_*).
    """
    conn_max = _conn_max_age()
    raw_url = (os.environ.get("DATABASE_URL") or "").strip()
    if raw_url:
        parsed = dj_database_url.parse(
            raw_url,
            conn_max_age=conn_max,
        )
        if not parsed.get("ENGINE"):
            raise ImproperlyConfigured(
                "DATABASE_URL is set but could not be parsed (missing ENGINE)."
            )
        return {"default": parsed}
    if ENVIRONMENT == "dev":
        sqlite_name = os.environ.get("DEV_SQLITE_NAME", "db_dev.sqlite3")
        return {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": BASE_DIR / sqlite_name,
            }
        }
    return postgresql_database(conn_max_age=conn_max)


DATABASES = resolve_databases()
# Observability tag for logs / APM (ignored by built-in database backends).
DATABASES["default"]["ENV"] = ENVIRONMENT

if not DATABASES.get("default", {}).get("ENGINE"):
    raise ImproperlyConfigured("DATABASES['default'] is missing ENGINE.")

_engine = DATABASES["default"]["ENGINE"]
if ENVIRONMENT in ("staging", "prod"):
    if "postgresql" not in _engine:
        raise ImproperlyConfigured(
            "PostgreSQL is required for staging and production. "
            "Use a postgres:// DATABASE_URL or django.db.backends.postgresql via DB_*."
        )

if ENVIRONMENT == "prod" and DEBUG:
    raise ImproperlyConfigured("DEBUG must be False in production.")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "rest_framework",
    "corsheaders",
    "django_htmx",
    "axes",
    "core",
    "accounts",
    "flash_sales",
    "orders",
    "payments",
    "products",
    "subscriptions",
    "partners",
    "analytics",
    "sslserver",
    "notifications",
    "delivery",
    "assist",
    "distrib",
    "studio",
    # Requis par `celery beat --scheduler django_celery_beat.schedulers:DatabaseScheduler`
    # (docker-compose.production.yml) : sans lui, beat ne demarre pas (F-20).
    "django_celery_beat",
]

PAYMENTS_WEBHOOK_SECRET = (os.environ.get("PAYMENTS_WEBHOOK_SECRET") or "").strip()
PAYMENTS_MOCK_SIMULATE_FAILURE = _env_bool(
    "PAYMENTS_MOCK_SIMULATE_FAILURE",
    default="false",
)

# Staging non indexable et redirection www (prod.py les active) : inactifs ailleurs.
SITE_NOINDEX = False
CANONICAL_HOST_REDIRECTS: dict[str, str] = {}

MIDDLEWARE = [
    "core.middleware.CanonicalHostMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.NoIndexMiddleware",
    "csp.middleware.CSPMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    # Boutique suspendue : ecritures refusees (liste d exemptions dans le module).
    "accounts.middleware.SuspendedShopReadOnlyMiddleware",
    # Dernier de la liste (recommandation django-axes) : remplace la reponse par
    # la page de verrouillage quand axes a bloque la tentative.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.seller_interests_count",
                "core.context_processors.active_live_sale",
                "core.context_processors.pwa_install",
                "core.context_processors.shop_suspension",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

AUTHENTICATION_BACKENDS = [
    # Axes en premier : il refuse (PermissionDenied) avant toute verification
    # du mot de passe quand le couple telephone + IP est verrouille.
    "axes.backends.AxesStandaloneBackend",
    "accounts.backends.PhoneAuthBackend",
    "django.contrib.auth.backends.ModelBackend",
]

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/seller/"
LOGOUT_REDIRECT_URL = "/"

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "accounts.validators.FrenchUserAttributeSimilarityValidator",
        # Le modele User n'a ni username ni email : similarite avec le numero et le nom.
        "OPTIONS": {"user_attributes": ("phone", "display_name")},
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# Argon2 — plus robuste que PBKDF2 par défaut (DJANGO_REFERENCE)
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Bamako"
USE_I18N = True
USE_TZ = True

STATIC_URL = _trailing_slash(os.environ.get("STATIC_URL") or "static/")
STATIC_ROOT = (
    Path(os.environ["STATIC_ROOT"].strip())
    if (os.environ.get("STATIC_ROOT") or "").strip()
    else BASE_DIR / "staticfiles"
)
STATICFILES_DIRS: list[Path] = []
_static_dir = BASE_DIR / "static"
if _static_dir.is_dir():
    STATICFILES_DIRS.append(_static_dir)

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

MEDIA_URL = _trailing_slash(os.environ.get("MEDIA_URL") or "media/")
MEDIA_ROOT = (
    Path(os.environ["MEDIA_ROOT"].strip())
    if (os.environ.get("MEDIA_ROOT") or "").strip()
    else BASE_DIR / "media"
)
# E4 : les notes vocales des clients (delivery/audio/) ne sont lisibles que par une vue authentifiée du vendeur
# propriétaire. Staging et production : Nginx sert le fichier (X-Accel-Redirect vers /_protected_media/) ;
# développement : Django (FileResponse). Aucune variable d'environnement : dérivé de ENVIRONMENT.
PROTECTED_MEDIA_X_ACCEL_REDIRECT = ENVIRONMENT in ("staging", "prod")
PROTECTED_MEDIA_URL_PREFIX = "/_protected_media/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

# URL publique de base (liens partages, QR codes, e-mails internes). Vide : l'hote de la
# requete est utilise.
HAYAFLASH_PUBLIC_BASE_URL = os.environ.get("HAYAFLASH_PUBLIC_BASE_URL", "").strip()

# E-mail (SMTP)
# ---------------------------------------------------------------------------
# Console par defaut (dev, tests) ; en staging/prod, EMAIL_BACKEND=
# django.core.mail.backends.smtp.EmailBackend + les variables EMAIL_* (SMTP LWS
# mail.hayaflash.com, port 465 SSL). Aucune valeur secrete dans le depot.
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT") or 25)
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_SSL = os.environ.get("EMAIL_USE_SSL", "false").lower() in ("1", "true", "yes")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "false").lower() in ("1", "true", "yes")
if EMAIL_USE_SSL and EMAIL_USE_TLS:
    # Django refuse ce couple (ValueError a l'envoi) : echouer des le demarrage.
    raise ImproperlyConfigured("EMAIL_USE_SSL et EMAIL_USE_TLS sont exclusifs.")
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT") or 15)
if os.environ.get("DEFAULT_FROM_EMAIL"):
    DEFAULT_FROM_EMAIL = os.environ["DEFAULT_FROM_EMAIL"]
# Expediteur des e-mails d'erreur Django (par defaut : meme adresse que DEFAULT_FROM_EMAIL).
SERVER_EMAIL = os.environ.get("SERVER_EMAIL") or globals().get(
    "DEFAULT_FROM_EMAIL", "root@localhost"
)
# Alerte a l'equipe a chaque inscription publique : adresses separees par des virgules.
# Vide (defaut) = desactive. A renseigner dans le .env du serveur.
TEAM_ALERT_EMAILS = parse_email_list(os.environ.get("TEAM_ALERT_EMAILS", ""))

SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# ── Content-Security-Policy ──────────────────────────────────────────────────
# Policy definie dans config/settings/_csp.py (partagee avec test.py, qui ne
# charge pas base.py) : voir ce fichier pour le detail et l'historique.
from ._csp import (  # noqa: E402, F401 -- settings re-exportes
    CSP_BASE_URI,
    CSP_CONNECT_SRC,
    CSP_DEFAULT_SRC,
    CSP_FONT_SRC,
    CSP_FRAME_ANCESTORS,
    CSP_IMG_SRC,
    CSP_MANIFEST_SRC,
    CSP_MEDIA_SRC,
    CSP_OBJECT_SRC,
    CSP_REPORT_ONLY,
    CSP_REPORT_URI,
    CSP_SCRIPT_SRC,
    CSP_STYLE_SRC,
    CSP_WORKER_SRC,
)

DATABASE_ROUTERS = ["config.db_router.DefaultRouter"]

# Upload limits — photos produits max 5 Mo
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# ── Celery ────────────────────────────────────────────────────────────────────
CELERY_BROKER_URL = REDIS_URL or "redis://localhost:6379/0"
# Comportement actuel rendu explicite (nouvel essai au demarrage) : supprime les deux
# avertissements « broker_connection_retry » du worker (Celery 6 changera le defaut).
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_RESULT_BACKEND = REDIS_URL or "redis://localhost:6379/0"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
# Files ecoutees par le worker : source unique, verifiee contre la commande `-Q` de
# docker-compose*.yml (core/tests_celery_queues.py). F-89 : sans file par defaut
# explicite, les taches partaient dans « celery », que personne ne consommait.
CELERY_WORKER_QUEUES = ("default", "flash_sales", "notifications")
# HayaStudio : file dediee, consommee par le seul service worker-studio (SPEC_09).
CELERY_TASK_ROUTES = {"studio.*": {"queue": "studio"}}
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_TRACK_STARTED = True

# ── Programme partenaires (app `partners`) ────────────────────────────────────
PARTNER_COMMISSION_PERCENT = 30
ORANGE_RETENTION_PERCENT = 1
PARTNER_COMMISSION_MONTHS = 12      # par vendeur recommande, depuis son 1er paiement
PARTNER_CONTRACT_MONTHS = 12        # contrat d'1 an, non renouvelable
PARTNER_FOUNDER_SLOTS = 8
PARTNER_MIN_PAYOUT_FCFA = 2000      # cumulable d'un mois a l'autre
PARTNER_PAYOUT_DEADLINE_DAY = 10    # versement avant le 10 du mois suivant
PARTNER_REFERRAL_COOKIE_DAYS = 30
PARTNER_INACTIVE_ALERT_DAYS = 60
PARTNER_TRIAL_DAYS = 30
PARTNER_ACCEPT_LINK_DAYS = 30
# D11 (lecture B) : inscription en libre-service de NOUVEAUX partenaires (lettre d'essai
# acceptée en ligne par un prospect). Fermée par défaut. La création et l'acceptation écrite
# par l'équipe restent possibles, et les partenaires existants ne sont pas touchés.
PARTNER_REGISTRATIONS_OPEN = _env_bool("PARTNER_REGISTRATIONS_OPEN", default="false")

# ── Identite de l'editeur (documents du programme partenaires) ───────────────
# Jamais de valeur inventee : tout est lu dans l'environnement. Un document dont une
# valeur utilisee est vide est « incomplet » : acceptation refusee hors dev.
# Boutiques maison : numero WhatsApp HayaFlash (chiffres avec indicatif) pour les clientes.
# Vide = la phrase de contact n'est pas affichee. Jamais de numero ecrit dans le code.
HAYAFLASH_TEAM_WHATSAPP = os.environ.get("HAYAFLASH_TEAM_WHATSAPP", "").strip()

LEGAL_ENTITY_NAME = (os.environ.get("LEGAL_ENTITY_NAME") or "ABEXPERTISES").strip()
LEGAL_ENTITY_FORM = os.environ.get("LEGAL_ENTITY_FORM", "").strip()
LEGAL_ENTITY_CAPITAL = os.environ.get("LEGAL_ENTITY_CAPITAL", "").strip()
LEGAL_ENTITY_ADDRESS = os.environ.get("LEGAL_ENTITY_ADDRESS", "").strip()
LEGAL_ENTITY_RCCM = os.environ.get("LEGAL_ENTITY_RCCM", "").strip()
LEGAL_ENTITY_CONTACT = os.environ.get("LEGAL_ENTITY_CONTACT", "").strip()
LEGAL_JURISDICTION = os.environ.get("LEGAL_JURISDICTION", "").strip()
# Hebergeur affiche dans les mentions legales (vide = mention generique, jamais de valeur en dur)
LEGAL_HOST_NAME = os.environ.get("LEGAL_HOST_NAME", "").strip()
LEGAL_HOST_ADDRESS = os.environ.get("LEGAL_HOST_ADDRESS", "").strip()
LEGAL_HOST_PHONE = os.environ.get("LEGAL_HOST_PHONE", "").strip()
# F-59 : delai (heures) apres lequel une commande jamais confirmee est annulee et
# son stock restitue (decision du mainteneur, 48 h). Lu par orders/services/expiration.py.
ORDER_PENDING_EXPIRY_HOURS = 48
CELERY_TASK_TIME_LIMIT = 30 * 60
CELERY_BEAT_SCHEDULE = {
    "auto-open-scheduled-sales": {
        "task": "flash_sales.auto_open_scheduled_sales",
        "schedule": 60.0,
    },
    "auto-close-live-sales": {
        "task": "flash_sales.auto_close_live_sales",
        "schedule": 60.0,
    },
    "send-pending-sale-reminders": {
        "task": "flash_sales.send_pending_sale_reminders",
        "schedule": 300.0,
    },
    # Filet de securite du webhook Orange Money : verifie les paiements en
    # attente (< 24 h) via l'API transactionstatus et active ceux reussis.
    "check-pending-orange-payments": {
        "task": "subscriptions.check_pending_orange_payments",
        "schedule": 300.0,
    },
    # F-59 : annule les commandes en attente depuis plus de ORDER_PENDING_EXPIRY_HOURS
    # et rend leur stock. File par defaut (« default »), ecoutee par le worker.
    "expire-pending-orders": {
        "task": "orders.expire_pending_orders",
        "schedule": 900.0,
    },
    # SPEC_06 : echeance de la confirmation cliente (sans effet si la fonction est coupee).
    "expire-client-confirmations": {
        "task": "orders.expire_client_confirmations",
        "schedule": 300.0,
    },
    # Sonde de /health/ (check "celery") : ecrit un timestamp dans le cache.
    "celery-heartbeat": {
        "task": "core.celery_heartbeat",
        "schedule": 60.0,
    },
}

# Module Distrib (SPEC_03 §5.4, §15.1) : planifie seulement si l'interrupteur est actif
# (les taches sont de toute facon des no-op quand il est coupe).
if DISTRIB_ENABLED:
    from celery.schedules import crontab

    CELERY_BEAT_SCHEDULE.update(
        {
            "distrib-reconcile-settlements": {
                "task": "distrib.reconcile_settlements",
                "schedule": 300.0,
            },
            "distrib-auto-confirm-settlements": {
                "task": "distrib.auto_confirm_settlements",
                "schedule": 900.0,
            },
            "distrib-accept-payouts": {
                "task": "distrib.accept_payouts",
                "schedule": 900.0,
            },
            # Releves hebdomadaires : lundi 00:05 (Mali = UTC+0, fuseau Africa/Bamako).
            "distrib-close-weekly-statements": {
                "task": "distrib.close_weekly_statements",
                "schedule": crontab(day_of_week=1, hour=0, minute=5),
            },
        }
    )

# ── Healthcheck Celery (config/api_urls.py:health) ────────────────────────────
# Age max (s) du dernier battement core.celery_heartbeat avant "stale".
# 180 s = 3 battements manques (planifies toutes les 60 s).
HEALTH_CELERY_MAX_AGE = int(os.environ.get("HEALTH_CELERY_MAX_AGE", "180"))
# False par defaut : un Celery "stale"/"missing" est signale dans le JSON et
# loggue en ERROR (-> Sentry), mais /health/ reste 200. En 503, le HEALTHCHECK
# Docker et infra/scripts/smoke_test.sh echoueraient juste apres un deploiement,
# avant le premier battement du worker -> rollback automatique de deploy.sh sur
# une release saine. A passer a True seulement si un monitoring externe doit
# alerter sur Celery via le code HTTP.
HEALTH_CELERY_REQUIRED = _env_bool("HEALTH_CELERY_REQUIRED")

# ── IP client derriere proxy (F-26) ───────────────────────────────────────────
# Reseaux (CIDR) dont l'en-tete X-Real-IP est cru : les proxys DE CONFIANCE qui
# parlent directement a Gunicorn. Vide (defaut, dev/test) = aucun en-tete cru,
# on n'utilise que REMOTE_ADDR. Lu par core/services/client_ip.py.
TRUSTED_PROXY_NETWORKS = _csv("TRUSTED_PROXY_NETWORKS")

# ── Anti-bot : verrouillage du login (django-axes) ────────────────────────────
# Verrou sur la COMBINAISON telephone + IP, jamais le telephone seul : sinon
# n'importe qui pourrait bloquer un vendeur en pleine vente. L'IP vient de
# l'unique extraction du projet (core/services/client_ip.py), pas de ipware.
AXES_ENABLED = True
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=30)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_USERNAME_CALLABLE = "core.services.axes_hooks.lockout_username"
AXES_CLIENT_IP_CALLABLE = "core.services.client_ip.get_client_ip"
AXES_LOCKOUT_CALLABLE = "core.services.axes_hooks.lockout_response"
AXES_LOCKOUT_MESSAGE = (
    "Trop de tentatives. Réessayez dans 30 minutes ou contactez le support "
    "WhatsApp depuis votre numéro inscrit."
)

# ── Anti-bot : limites de debit Django (core/services/rate_limit.py) ──────────
# (maximum, fenetre en secondes). Par IP sur login/inscription ; par NUMERO de
# telephone acheteur sur les commandes (CGNAT : une IP mobile malienne est
# partagee par beaucoup d'acheteurs, donc pas de limite fine par IP la-bas).
RATELIMIT_ENABLE = True
RATELIMIT_LOGIN_IP = (10, 60)
RATELIMIT_REGISTER_IP = (5, 60 * 60)
# F-15 : par numero (cle hachee), en plus de l'IP. 5 tentatives / 30 min : assez pour
# les fautes de frappe d'un vrai vendeur, bien en deca d'un martelage. Cle par numero
# et non par IP : derriere un CGNAT malien, beaucoup d'utilisateurs partagent une IP.
RATELIMIT_REGISTER_PHONE = (5, 30 * 60)
RATELIMIT_ORDER_PHONE = (10, 10 * 60)
RATELIMIT_REFERRAL_IP = (60, 60)
# SPEC_06 : page et actions de confirmation par la cliente (par IP, large : CGNAT) ;
# ressaisie du mot de passe pour changer le numero de paiement (par compte).
RATELIMIT_CONFIRMATION_IP = (60, 60)
RATELIMIT_PAYMENT_PHONE = (5, 15 * 60)
RATELIMIT_PARTNER_LINK_IP = (30, 60)
# Signalement public d'une boutique : 5 soumissions par heure et par IP (toutes, pas seulement les echecs).
RATELIMIT_SHOP_REPORT_IP = (5, 60 * 60)

# ── Django REST Framework ─────────────────────────────────────────────────────
# ── Django REST Framework ─────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    # Variantes qui identifient le client via core.services.client_ip (F-26),
    # et non via l'en-tete X-Forwarded-For brut que DRF lirait par defaut.
    "DEFAULT_THROTTLE_CLASSES": [
        "core.throttling.TrustedProxyAnonRateThrottle",
        "core.throttling.TrustedProxyUserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/minute",
        "user": "100/minute",
    },
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
    ],
}

# ── Notifications SMS ─────────────────────────────────────────────────────────
# D3 (decision du 18/10) : AUCUN SMS au lancement. Le code d'envoi reste en place
# mais inactif tant que cette variable n'est pas mise a true ET que les cles
# Orange SMS sont renseignees. Voir notifications/services/sms.py:sms_enabled.
SMS_NOTIFICATIONS_ENABLED = os.environ.get(
    "SMS_NOTIFICATIONS_ENABLED", "false"
).strip().lower() in ("1", "true", "yes")
ORANGE_SMS_API_KEY = (os.environ.get("ORANGE_SMS_API_KEY") or "").strip()
ORANGE_SMS_BASE_URL = (
    os.environ.get("ORANGE_SMS_BASE_URL") or "https://api.orange.com/smsmessaging/v1"
).strip()

# ── Orange Money Paiement (abonnements) ───────────────────────────────────────
from ._orange import orange_settings  # noqa: E402

# ORANGE_ML_* (documentees dans .env.example) ou ORANGE_MONEY_* : ORANGE_ML_* l'emporte (_orange.py).
_ORANGE = orange_settings(os.environ)
ORANGE_MONEY_CLIENT_ID = _ORANGE["ORANGE_MONEY_CLIENT_ID"]
ORANGE_MONEY_CLIENT_SECRET = _ORANGE["ORANGE_MONEY_CLIENT_SECRET"]
ORANGE_MONEY_MERCHANT_KEY = _ORANGE["ORANGE_MONEY_MERCHANT_KEY"]
# URLs de callback Orange Money — stables entre dev (ngrok) et prod (VPS).
# En dev : ORANGE_ML_BASE_URL=https://xxxx.ngrok-free.app
# En prod : les 3 URLs specifiques ci-dessous prennent le dessus.
ORANGE_MONEY_BASE_URL = _ORANGE["ORANGE_MONEY_BASE_URL"]
# URLs fixes de retour/annulation/webhook (doivent etre HTTPS publiques)
# Si definies, elles remplacent les URLs calculees dynamiquement.
ORANGE_MONEY_RETURN_URL = _ORANGE["ORANGE_MONEY_RETURN_URL"]
ORANGE_MONEY_CANCEL_URL = _ORANGE["ORANGE_MONEY_CANCEL_URL"]
ORANGE_MONEY_NOTIFY_URL = _ORANGE["ORANGE_MONEY_NOTIFY_URL"]
# Timeout des appels a l'API Orange (secondes) et devise (XOF pour le Mali).
ORANGE_MONEY_TIMEOUT = _ORANGE["ORANGE_MONEY_TIMEOUT"]
ORANGE_MONEY_CURRENCY = _ORANGE["ORANGE_MONEY_CURRENCY"]

# ── Sentry DSN (production uniquement) ───────────────────────────────────────
SENTRY_DSN = (os.environ.get("SENTRY_DSN") or "").strip()

# Note: do not open DB connections here — Django is still binding settings to
# ``django.db.connections`` during import. Use ``python manage.py migrate`` or a
# deployment probe to verify connectivity after startup.

# ── HayaStudio (SPEC_09) ──────────────────────────────────────────────────────
STUDIO_ENABLED = _env_bool("STUDIO_ENABLED", default="false")
STUDIO_REMBG_MODEL = (os.environ.get("STUDIO_REMBG_MODEL") or "silueta").strip()
if STUDIO_ENABLED:
    # Purge quotidienne (file `studio`, consommee par worker-studio uniquement).
    CELERY_BEAT_SCHEDULE["studio-cleanup"] = {"task": "studio.cleanup", "schedule": 86400.0}
