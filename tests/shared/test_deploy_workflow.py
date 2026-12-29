import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.area_checks

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/deploy.yml"


def deploy_workflow():
    return yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)


def test_deploy_only_runs_from_release_tags_in_production():
    workflow = deploy_workflow()
    assert workflow["on"]["push"] == {"tags": ["v*"]}
    assert set(workflow["on"]) == {"push", "workflow_dispatch"}
    assert workflow["on"]["workflow_dispatch"]["inputs"]["tag"]["required"] == "true"
    assert set(workflow["jobs"]) == {"deploy"}
    job = workflow["jobs"]["deploy"]
    assert job["environment"] == "production"
    assert job["if"] == "startsWith(github.ref, 'refs/tags/v')"
    assert workflow["concurrency"]["cancel-in-progress"] == "false"
    assert (
        job["steps"][1]["with"]["ref"] == "refs/tags/${{ steps.release.outputs.tag }}"
    )
    liveness = next(
        step
        for step in job["steps"]
        if step.get("name") == "Wait for application liveness"
    )
    assert '"$APP_URL/healthz"' in liveness["run"]
    assert '"$status" == "200"' in liveness["run"]
    deploy = next(
        step for step in job["steps"] if step.get("name") == "Deploy app infrastructure"
    )
    assert "DJANGO_SECRET_KEY_REFERENCE" not in str(job)
    assert "add-mask" in deploy["run"]
    assert "mask_value=${django_secret_key//'%'/'%25'}" in deploy["run"]
    assert "mask_value=${mask_value//$'\\r'/'%0D'}" in deploy["run"]
    assert "mask_value=${mask_value//$'\\n'/'%0A'}" in deploy["run"]
    assert "openssl rand -base64 48" in deploy["run"]
    assert '"djangoSecretKey": {"value": sys.argv[1]}' in deploy["run"]
    assert '"$django_secret_key_parameter"' in deploy["run"]


@pytest.mark.parametrize(
    ("app_exists", "existing_key"),
    [
        (True, "kept-existing-signing-key"),
        (True, "None"),
        (True, "@generated-signing-key"),
        (True, "value%25with\nnewline"),
        (False, ""),
    ],
)
def test_infrastructure_deploy_preserves_or_generates_signing_key(
    tmp_path, app_exists, existing_key
):
    az = tmp_path / "az"
    calls = tmp_path / "az-calls"
    az.write_text(
        "#!/bin/bash\n"
        'printf "%s\\n" "$@" >> "$AZ_CALLS"\n'
        'if [[ "$1 $2" == "webapp list" ]]; then\n'
        '  if [[ "$APP_EXISTS" == "yes" ]]; then printf "%s\\n" "$APP_NAME"; fi\n'
        'elif [[ "$1 $2" == "webapp config" ]]; then\n'
        '  printf "%s" "$EXISTING_KEY"\n'
        'elif [[ "$1 $2" == "deployment group" ]]; then\n'
        "  for ((i = 1; i <= $#; i++)); do\n"
        '    if [[ "${!i}" == \\{* ]]; then\n'
        '      printf "%s" "${!i}" > "$AZ_PARAMETERS_CAPTURE"\n'
        "    fi\n"
        "  done\n"
        "  printf 'https://app.example.test\\n'\n"
        "fi\n"
    )
    az.chmod(0o755)
    summary = tmp_path / "summary"
    github_env = tmp_path / "github-env"
    parameters_capture = tmp_path / "parameters"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "AZ_CALLS": str(calls),
        "APP_EXISTS": "yes" if app_exists else "no",
        "EXISTING_KEY": existing_key,
        "APP_RESOURCE_GROUP": "app-rg",
        "APP_NAME": "app",
        "PLAN_RESOURCE_ID": "/subscriptions/test/plan",
        "POSTGRES_HOST": "db.example.test",
        "DATABASE_NAME": "app_db",
        "APPLICATIONINSIGHTS_CONNECTION_STRING": "InstrumentationKey=test",
        "APP_LOCATION": "swedencentral",
        "GITHUB_ENV": str(github_env),
        "GITHUB_STEP_SUMMARY": str(summary),
        "AZ_PARAMETERS_CAPTURE": str(parameters_capture),
    }
    script = next(
        step["run"]
        for step in deploy_workflow()["jobs"]["deploy"]["steps"]
        if step.get("name") == "Deploy app infrastructure"
    )
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    parameters = json.loads(parameters_capture.read_text())
    assert set(parameters) == {"djangoSecretKey"}
    if app_exists and existing_key not in ("", "None"):
        signing_key = existing_key
    else:
        signing_key = parameters["djangoSecretKey"]["value"]
        assert len(signing_key) >= 32
    assert parameters["djangoSecretKey"]["value"] == signing_key
    masked_key = (
        signing_key.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    )
    assert f"::add-mask::{masked_key}" in result.stdout
    assert signing_key not in github_env.read_text()
    assert signing_key not in summary.read_text()
    assert "APP_URL=https://app.example.test" in github_env.read_text()


@pytest.mark.parametrize(
    ("event", "push_tag", "input_tag", "exists", "valid", "expected"),
    [
        ("push", "v2.0.0", "", True, True, "v2.0.0"),
        ("workflow_dispatch", "v2.0.0", "v1.0.0", True, True, "v1.0.0"),
        ("workflow_dispatch", "v2.0.0", "main", True, False, ""),
        ("workflow_dispatch", "v2.0.0", "v1.0.0", False, False, ""),
    ],
)
def test_release_validation(
    tmp_path, event, push_tag, input_tag, exists, valid, expected
):
    gh = tmp_path / "gh"
    gh.write_text(
        "#!/bin/bash\n"
        'if [[ "$2" == */git/ref/tags/* ]]; then\n'
        '  [[ "$TAG_EXISTS" == "yes" ]]\n'
        "else\n"
        "  echo '2026-01-01T00:00:00Z'\n"
        "fi\n"
    )
    gh.chmod(0o755)
    output = tmp_path / "output"
    summary = tmp_path / "summary"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "EVENT_NAME": event,
        "PUSH_TAG": push_tag,
        "INPUT_TAG": input_tag,
        "TAG_EXISTS": "yes" if exists else "no",
        "GITHUB_REPOSITORY": "owner/repo",
        "GITHUB_RUN_ID": "123",
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    script = deploy_workflow()["jobs"]["deploy"]["steps"][0]["run"]
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) is valid
    if valid:
        assert output.read_text() == f"tag={expected}\n"
        assert "2026-01-01T00:00:00Z" in summary.read_text()
