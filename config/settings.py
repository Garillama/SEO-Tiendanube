"""Settings shared by local development and future deployments."""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("Configura DJANGO_SECRET_KEY con al menos 50 caracteres privados.")
DEBUG = os.environ.get("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = [host.strip() for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",") if host.strip()]

INSTALLED_APPS = [
    "workspace.apps.OperatorAdminConfig", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "dashboard.apps.DashboardConfig", "workspace.apps.WorkspaceConfig", "tiendanube.apps.TiendanubeConfig",
    "audits.apps.AuditsConfig",
    "searchconsole",
    "reporting",
    "workbench", "analytics",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "workspace.middleware.PrivateWorkspaceMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DB_ENGINE = os.environ.get("DB_ENGINE", "sqlite")
if DB_ENGINE == "sqlite":
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "var" / "db.sqlite3"}}
elif DB_ENGINE == "postgresql":
    database_name = os.environ.get("POSTGRES_DB")
    database_user = os.environ.get("POSTGRES_USER")
    if not database_name or not database_user:
        raise ImproperlyConfigured("PostgreSQL requiere POSTGRES_DB y POSTGRES_USER propios del proyecto.")
    test_database_name = os.environ.get("POSTGRES_TEST_DB", f"test_{database_name}")
    if not test_database_name or test_database_name == database_name:
        raise ImproperlyConfigured("La base de pruebas PostgreSQL debe ser distinta de la base de aplicación.")
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql", "NAME": database_name,
        "USER": database_user, "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "OPTIONS": {"connect_timeout": 5},
        "TEST": {"NAME": test_database_name},
    }}
else:
    raise ImproperlyConfigured("DB_ENGINE debe ser sqlite o postgresql.")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Mexico_City"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "var" / "static"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
X_FRAME_OPTIONS = "DENY"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "workspace"
LOGOUT_REDIRECT_URL = "home"

CLUSTOK_API_KEY = os.environ.get("CLUSTOK_API_KEY", "")
CLUSTOK_APP_SLUG = os.environ.get("CLUSTOK_APP_SLUG", "clustok")
TIENDANUBE_ENCRYPTION_KEY = os.environ.get("TIENDANUBE_ENCRYPTION_KEY", "")
TIENDANUBE_CLI_BIN = os.environ.get("TIENDANUBE_CLI_BIN", "tiendanube")
# Local-only credentials and downloaded source stay outside version control.
TIENDANUBE_CLI_ROOT = BASE_DIR / "var" / "theme-cli"
GOOGLE_SEARCH_CLIENT_ID = os.environ.get("GOOGLE_SEARCH_CLIENT_ID", "")
GOOGLE_SEARCH_CLIENT_SECRET = os.environ.get("GOOGLE_SEARCH_CLIENT_SECRET", "")
GOOGLE_SEARCH_REDIRECT_URI = os.environ.get("GOOGLE_SEARCH_REDIRECT_URI", "")
GOOGLE_SEARCH_ENCRYPTION_KEY = os.environ.get("GOOGLE_SEARCH_ENCRYPTION_KEY", "")
GOOGLE_ANALYTICS_CLIENT_ID = os.environ.get("GOOGLE_ANALYTICS_CLIENT_ID", "")
GOOGLE_ANALYTICS_CLIENT_SECRET = os.environ.get("GOOGLE_ANALYTICS_CLIENT_SECRET", "")
GOOGLE_ANALYTICS_REDIRECT_URI = os.environ.get("GOOGLE_ANALYTICS_REDIRECT_URI", "")
GOOGLE_ANALYTICS_ENCRYPTION_KEY = os.environ.get("GOOGLE_ANALYTICS_ENCRYPTION_KEY", "")
LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "filters": {"oauth_query": {"()": "searchconsole.security.OAuthQueryFilter"}},
    "handlers": {"private_console": {"class": "logging.StreamHandler", "filters": ["oauth_query"]}},
    "loggers": {
        "django.server": {"handlers": ["private_console"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["private_console"], "level": "WARNING", "propagate": False},
    },
}

# Solo en el servidor; Google admite llamadas sin clave con cuota limitada.
PAGESPEED_API_KEY = os.environ.get("PAGESPEED_API_KEY", "")
