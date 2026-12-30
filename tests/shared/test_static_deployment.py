import gzip
import importlib.util
import os
from pathlib import Path

import pytest
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.http import HttpResponse
from django.middleware.csp import ContentSecurityPolicyMiddleware
from django.test import Client, RequestFactory, override_settings

pytestmark = pytest.mark.area_pages

ROOT = Path(__file__).resolve().parents[2]
AZURE_ENV = {
    "WEBSITE_SITE_NAME": "test-app",
    "WEBSITE_HOSTNAME": "test-app.example.invalid",
    "DJANGO_SECRET_KEY": "test-only-signing-key-not-a-production-secret",
    "POSTGRES_HOST": "test.example.invalid",
    "POSTGRES_DB": "test",
    "POSTGRES_USER": "test",
}


def load_settings(monkeypatch, environment):
    for name in os.environ:
        if name.startswith(("POSTGRES_", "DJANGO_", "WEBSITE_")):
            monkeypatch.delenv(name)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    spec = importlib.util.spec_from_file_location(
        "config.test_static_settings", ROOT / "config/settings.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_static_settings_for_azure_and_local(monkeypatch):
    azure = load_settings(monkeypatch, AZURE_ENV)
    local = load_settings(monkeypatch, {"DJANGO_DEVELOPMENT": "1"})
    assert azure.STATIC_ROOT == local.STATIC_ROOT == ROOT / "staticfiles"
    assert azure.MIDDLEWARE[0:3] == [
        "django.middleware.csp.ContentSecurityPolicyMiddleware",
        "django.middleware.security.SecurityMiddleware",
        "whitenoise.middleware.WhiteNoiseMiddleware",
    ]
    assert local.MIDDLEWARE == azure.MIDDLEWARE
    assert not hasattr(local, "STORAGES")
    assert azure.STORAGES["staticfiles"]["BACKEND"] == (
        "whitenoise.storage.CompressedManifestStaticFilesStorage"
    )
    assert "staticfiles/" in (ROOT / ".gitignore").read_text().splitlines()


@pytest.mark.django_db
def test_content_security_policy_on_pages(client):
    from config import app_settings

    expected = {
        "default-src": ["'self'"],
        "script-src": ["'self'"],
        "style-src": ["'self'"],
        "style-src-attr": ["'unsafe-inline'"],
        "img-src": ["'self'"],
        "font-src": ["'self'"],
        "connect-src": ["'self'"],
        "worker-src": ["'self'"],
        "frame-ancestors": ["'none'"],
        "form-action": ["'self'"],
        "base-uri": ["'self'"],
        "object-src": ["'none'"],
    }
    for directive, sources in getattr(app_settings, "CSP_ADDITIONS", {}).items():
        expected[directive].extend(sources)

    client.post("/dev/people/", {"email": "owner@example.invalid"})
    for path in ("/", "/example/", "/dev/patterns/", "/missing/"):
        response = client.get(path)
        directives = {
            parts[0]: parts[1:]
            for directive in response["Content-Security-Policy"].split("; ")
            if (parts := directive.split())
        }
        assert directives == expected
        assert "Content-Security-Policy-Report-Only" not in response


@pytest.mark.parametrize("existing_setting", [True, False])
def test_content_security_policy_app_additions(monkeypatch, existing_setting):
    from config import app_settings

    if not existing_setting:
        monkeypatch.delattr(app_settings, "CSP_ADDITIONS", raising=False)
    additions = {
        "script-src": ["https://scripts.example.invalid"],
        "worker-src": ["blob:"],
        "connect-src": ["https://tiles.openfreemap.org"],
        "img-src": ["https://images.example.invalid"],
        "font-src": ["https://fonts.example.invalid"],
        "style-src": ["https://styles.example.invalid"],
        "style-src-attr": ["https://styles.example.invalid"],
    }
    monkeypatch.setattr(app_settings, "CSP_ADDITIONS", additions, raising=False)
    monkeypatch.setattr(app_settings, "SECURE_CSP", {}, raising=False)
    monkeypatch.setattr(app_settings, "MIDDLEWARE", [], raising=False)
    config = load_settings(monkeypatch, {"DJANGO_DEVELOPMENT": "1"})
    assert config.MIDDLEWARE == [
        "django.middleware.csp.ContentSecurityPolicyMiddleware"
    ]
    for directive, sources in additions.items():
        assert config.SECURE_CSP[directive][-1:] == sources
    assert config.SECURE_CSP["script-src"][0] == "'self'"
    assert config.SECURE_CSP["frame-ancestors"] == ["'none'"]
    with override_settings(SECURE_CSP=config.SECURE_CSP):
        response = ContentSecurityPolicyMiddleware(lambda request: HttpResponse())(
            RequestFactory().get("/")
        )
    assert (
        "connect-src 'self' https://tiles.openfreemap.org"
        in response["Content-Security-Policy"]
    )
    assert "worker-src 'self' blob:" in response["Content-Security-Policy"]


@pytest.mark.parametrize(
    ("directive", "source"),
    [
        ("script-src", "'unsafe-inline'"),
        ("connect-src", "'unsafe-eval'"),
        ("style-src", "'unsafe-inline'"),
        ("script-src", "'strict-dynamic'"),
        ("connect-src", "'none'"),
        ("img-src", "https://example.invalid;script-src *"),
    ],
)
def test_content_security_policy_rejects_unsafe_additions(
    monkeypatch, directive, source
):
    from config import app_settings

    monkeypatch.setattr(
        app_settings, "CSP_ADDITIONS", {directive: [source]}, raising=False
    )
    with pytest.raises(ImproperlyConfigured, match="Invalid CSP source"):
        load_settings(monkeypatch, {"DJANGO_DEVELOPMENT": "1"})


@pytest.mark.parametrize(
    ("additions", "message"),
    [
        ({"default-src": ["https://example.invalid"]}, "Invalid CSP additions"),
        ({"frame-ancestors": ["https://example.invalid"]}, "Invalid CSP additions"),
        ([], "CSP_ADDITIONS must be a dictionary"),
        ({"connect-src": "https://example.invalid"}, "Invalid CSP additions"),
    ],
)
def test_content_security_policy_rejects_invalid_additions(
    monkeypatch, additions, message
):
    from config import app_settings

    monkeypatch.setattr(app_settings, "CSP_ADDITIONS", additions, raising=False)
    with pytest.raises(ImproperlyConfigured, match=message):
        load_settings(monkeypatch, {"DJANGO_DEVELOPMENT": "1"})


def test_collected_static_files_are_hashed_compressed_and_served(monkeypatch, tmp_path):
    azure = load_settings(monkeypatch, AZURE_ENV)
    with override_settings(
        STATIC_ROOT=tmp_path,
        STORAGES=azure.STORAGES,
        DEBUG=False,
        ALLOWED_HOSTS=["testserver"],
    ):
        call_command("collectstatic", interactive=False, verbosity=0)
        assert (tmp_path / "staticfiles.json").is_file()
        client = Client()
        for name in (
            "shared/style.css",
            "shared/print.css",
            "shared/htmx-2.0.8.min.js",
        ):
            url = staticfiles_storage.url(name)
            assert url != f"/static/{name}"
            response = client.get(url, HTTP_ACCEPT_ENCODING="gzip")
            assert response.status_code == 200
            assert response["Content-Encoding"] == "gzip"
            assert "immutable" in response["Cache-Control"]
            assert (
                gzip.decompress(b"".join(response.streaming_content))
                == (tmp_path / url.removeprefix("/static/")).read_bytes()
            )
