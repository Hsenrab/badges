import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

from . import app_settings

BASE_DIR = Path(__file__).resolve().parent.parent
APP_NAME = app_settings.APP_NAME
APP_TITLE = app_settings.APP_TITLE
DEVELOPMENT = os.environ.get("DJANGO_DEVELOPMENT") == "1"
AZURE = "WEBSITE_SITE_NAME" in os.environ

if AZURE and DEVELOPMENT:
    raise ImproperlyConfigured("The dev stand-in cannot run on Azure App Service")
if not DEVELOPMENT and not AZURE:
    raise ImproperlyConfigured("The dev stand-in requires DJANGO_DEVELOPMENT=1")


def setting(name, development_default):
    value = os.environ.get(name)
    if value:
        return value
    if DEVELOPMENT:
        return development_default
    raise ImproperlyConfigured(f"{name} must be set")


SECRET_KEY = setting("DJANGO_SECRET_KEY", "local-development-only-not-a-secret")
if SECRET_KEY.startswith("@Microsoft.KeyVault("):
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY contains an unresolved Azure Key Vault reference"
    )
DEBUG = DEVELOPMENT and os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = (
    [os.environ["WEBSITE_HOSTNAME"]]
    if AZURE
    else os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
)
SESSION_COOKIE_SECURE = AZURE
CSRF_COOKIE_SECURE = AZURE
if AZURE:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.messages",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "shared.access",
    "shared.example",
    "shared.ui",
    APP_NAME,
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "shared" / "templates"],
        "OPTIONS": {
            "context_processors": [
                "shared.access.context.header",
                "django.template.context_processors.request",
                "django.contrib.messages.context_processors.messages",
            ],
            "loaders": [
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
                (
                    "django.template.loaders.filesystem.Loader",
                    [BASE_DIR / "shared" / "defaults"],
                ),
            ],
        },
    }
]
DATABASES = {
    "default": {
        "ENGINE": "shared.db" if AZURE else "django.db.backends.postgresql",
        "HOST": setting("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "NAME": setting("POSTGRES_DB", "postgres"),
        "USER": setting("POSTGRES_USER", "postgres"),
        **(
            {"OPTIONS": {"sslmode": "require"}}
            if AZURE
            else {"PASSWORD": setting("POSTGRES_PASSWORD", "postgres")}
        ),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
DATE_FORMAT = "d M y"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "shared" / "static"]
if AZURE:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        },
    }

globals().update(
    {name: value for name, value in vars(app_settings).items() if name.isupper()}
)

MIDDLEWARE = [
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    *[
        middleware
        for middleware in MIDDLEWARE
        if middleware != "django.middleware.csp.ContentSecurityPolicyMiddleware"
    ],
]
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF],
    "style-src-attr": [CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "worker-src": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "form-action": [CSP.SELF],
    "base-uri": [CSP.SELF],
    "object-src": [CSP.NONE],
}
_csp_additions = getattr(app_settings, "CSP_ADDITIONS", {})
if not isinstance(_csp_additions, dict):
    raise ImproperlyConfigured("CSP_ADDITIONS must be a dictionary")
for directive, sources in _csp_additions.items():
    if directive not in {
        "script-src",
        "style-src",
        "style-src-attr",
        "img-src",
        "font-src",
        "connect-src",
        "worker-src",
    } or not isinstance(sources, (list, tuple)):
        raise ImproperlyConfigured(f"Invalid CSP additions for {directive}")
    for source in sources:
        if (
            not isinstance(source, str)
            or not source
            or any(char.isspace() or char in ";," for char in source)
            or "unsafe-eval" in source.lower()
            or source.lower() in {"'none'", "'strict-dynamic'"}
            or (source.lower() == "'unsafe-inline'" and directive != "style-src-attr")
        ):
            raise ImproperlyConfigured(f"Invalid CSP source {source!r} for {directive}")
        SECURE_CSP[directive].append(source)
