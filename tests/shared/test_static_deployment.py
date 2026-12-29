import gzip
import importlib.util
import os
from pathlib import Path

import pytest
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management import call_command
from django.test import Client, override_settings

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
    assert azure.MIDDLEWARE[0:2] == [
        "django.middleware.security.SecurityMiddleware",
        "whitenoise.middleware.WhiteNoiseMiddleware",
    ]
    assert local.MIDDLEWARE == azure.MIDDLEWARE
    assert not hasattr(local, "STORAGES")
    assert azure.STORAGES["staticfiles"]["BACKEND"] == (
        "whitenoise.storage.CompressedManifestStaticFilesStorage"
    )
    assert "staticfiles/" in (ROOT / ".gitignore").read_text().splitlines()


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
