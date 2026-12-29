import importlib.util
import os
from pathlib import Path
from unittest.mock import Mock, call

import pytest
from azure.core.credentials import AccessToken
from azure.core.exceptions import ClientAuthenticationError
from django.core.exceptions import ImproperlyConfigured
from django.db import connection

from shared.db import base

pytestmark = pytest.mark.area_database


def load_settings(monkeypatch, environment):
    for name in os.environ:
        if name.startswith(("POSTGRES_", "DJANGO_", "WEBSITE_")):
            monkeypatch.delenv(name)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    spec = importlib.util.spec_from_file_location(
        "config.test_settings",
        Path(__file__).resolve().parents[2] / "config/settings.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


AZURE_ENV = {
    "WEBSITE_SITE_NAME": "test-app",
    "WEBSITE_HOSTNAME": "test-app-unique.swedencentral.azurewebsites.net",
    "AZURE_CLIENT_ID": "test-managed-identity-client-id",
    "DJANGO_SECRET_KEY": "test-only-signing-key-not-a-production-secret",
    "POSTGRES_HOST": "shared.postgres.database.azure.com",
    "POSTGRES_DB": "app_database",
    "POSTGRES_USER": "test-app-id",
}


def test_azure_database_options_and_token_refresh(monkeypatch):
    settings = load_settings(
        monkeypatch,
        {**AZURE_ENV, "POSTGRES_PASSWORD": "ignored", "DJANGO_DEBUG": "1"},
    )
    database = settings.DATABASES["default"]
    assert database == {
        "ENGINE": "shared.db",
        "HOST": AZURE_ENV["POSTGRES_HOST"],
        "PORT": "5432",
        "NAME": "app_database",
        "USER": "test-app-id",
        "OPTIONS": {"sslmode": "require"},
    }
    assert settings.DEBUG is False
    assert settings.ALLOWED_HOSTS == [AZURE_ENV["WEBSITE_HOSTNAME"]]
    assert settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE
    assert settings.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
    credential = Mock()
    credential.get_token.side_effect = [
        AccessToken("first-token", 100),
        AccessToken("refreshed-token", 200),
        ClientAuthenticationError("Identity unavailable"),
    ]
    monkeypatch.setattr(base, "credential", credential)
    backend = base.DatabaseWrapper({**connection.settings_dict, **database})
    for token in ("first-token", "refreshed-token"):
        params = backend.get_connection_params()
        assert params["password"] == token
        assert params["host"] == AZURE_ENV["POSTGRES_HOST"]
        assert params["dbname"] == "app_database"
        assert params["user"] == "test-app-id"
        assert params["port"] == "5432"
        assert params["sslmode"] == "require"
    with pytest.raises(ClientAuthenticationError, match="Identity unavailable"):
        backend.get_connection_params()
    assert (
        credential.get_token.call_args_list
        == [call("https://ossrdbms-aad.database.windows.net/.default")] * 3
    )


def test_azure_database_credential_uses_configured_client_id(monkeypatch):
    original_credential = base.credential
    original_factory = base.ManagedIdentityCredential
    original_wrapper = base.DatabaseWrapper
    monkeypatch.setattr(base, "credential", original_credential)
    monkeypatch.setattr(base, "ManagedIdentityCredential", original_factory)
    monkeypatch.setattr(base, "DatabaseWrapper", original_wrapper)
    credential_factory = Mock()
    monkeypatch.setenv("AZURE_CLIENT_ID", "test-managed-identity-client-id")
    monkeypatch.setattr("azure.identity.ManagedIdentityCredential", credential_factory)

    importlib.reload(base)

    credential_factory.assert_called_once_with(
        client_id="test-managed-identity-client-id"
    )


@pytest.mark.parametrize(
    "missing", ["DJANGO_SECRET_KEY", "POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER"]
)
def test_azure_requires_configuration(monkeypatch, missing):
    environment = {name: value for name, value in AZURE_ENV.items() if name != missing}
    with pytest.raises(ImproperlyConfigured, match=f"{missing} must be set"):
        load_settings(monkeypatch, environment)


@pytest.mark.parametrize(
    "overrides", [{}, {"POSTGRES_PORT": "5433", "POSTGRES_DB": "local"}]
)
def test_local_database_settings_unchanged(monkeypatch, overrides):
    settings = load_settings(monkeypatch, {"DJANGO_DEVELOPMENT": "1", **overrides})
    assert settings.DATABASES["default"] == {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "127.0.0.1",
        "PORT": overrides.get("POSTGRES_PORT", "5432"),
        "NAME": overrides.get("POSTGRES_DB", "postgres"),
        "USER": "postgres",
        "PASSWORD": "postgres",
    }
    assert settings.DEBUG is True
    assert settings.ALLOWED_HOSTS == ["localhost", "127.0.0.1"]
