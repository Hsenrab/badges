import json
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.area_checks

CHECK = Path(__file__).resolve().parents[2] / "scripts" / "check-bicep"


def test_bicep_validation_checks_all_files(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    (tmp_path / "valid.bicep").write_text("param name string = 'test'\n")
    broken = nested / "broken.bicep"
    broken.write_text("this is not valid bicep\n")
    result = subprocess.run(
        ["bash", CHECK, tmp_path], capture_output=True, text=True, check=False
    )
    assert result.returncode != 0
    assert "broken.bicep" in result.stderr

    broken.unlink()
    result = subprocess.run(
        ["bash", CHECK, tmp_path], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_app_infrastructure_contract():
    root = CHECK.parents[1]
    result = subprocess.run(
        ["bicep", "build", root / "infra/main.bicep", "--no-restore", "--stdout"],
        capture_output=True,
        text=True,
        check=True,
    )
    template = json.loads(result.stdout)
    assert template["parameters"]["location"]["defaultValue"] == "swedencentral"
    key = template["parameters"]["djangoSecretKey"]
    assert key["type"] == "securestring"
    assert "defaultValue" not in key
    [web_app] = template["resources"]
    assert web_app["type"] == "Microsoft.Web/sites"
    assert web_app["identity"]["type"] == "UserAssigned"
    [identity_id] = web_app["identity"]["userAssignedIdentities"]
    assert "appName" in identity_id
    assert "format('{0}-id'" in identity_id
    assert web_app["tags"] == {"app": "[parameters('appName')]"}
    properties = web_app["properties"]
    assert properties["serverFarmId"] == "[parameters('planResourceId')]"
    assert properties["httpsOnly"] is True
    config = properties["siteConfig"]
    assert (
        config["linuxFxVersion"]
        == f"PYTHON|{(root / '.python-version').read_text().strip()}"
    )
    assert config["appCommandLine"] == (
        "python manage.py migrate --noinput && "
        "python manage.py collectstatic --noinput && "
        "gunicorn config.wsgi:application --bind=0.0.0.0:8000"
    )
    settings = {item["name"]: item["value"] for item in config["appSettings"]}
    assert settings["POSTGRES_HOST"] == "[parameters('postgresHost')]"
    assert settings["POSTGRES_DB"] == "[parameters('databaseName')]"
    assert "format('{0}-id'" in settings["POSTGRES_USER"]
    assert settings["AZURE_CLIENT_ID"].endswith(".clientId]")
    assert settings["DJANGO_SETTINGS_MODULE"] == "config.settings"
    assert settings["APPLICATIONINSIGHTS_CONNECTION_STRING"] == (
        "[parameters('applicationInsightsConnectionString')]"
    )
    assert not any(
        "SecretKey" in str(output) for output in template["outputs"].values()
    )
