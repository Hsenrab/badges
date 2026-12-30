import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = [pytest.mark.area_checks, pytest.mark.starter_only]

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def setup_runner(tmp_path):
    python = tmp_path / "python"
    python.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\n'
        'case "$*" in *"$FAIL_COMMAND"*) [ -z "$FAIL_COMMAND" ] || exit 1;; esac\n'
    )
    python.chmod(0o755)
    calls = tmp_path / "calls"

    def run(host_index=None, fail_command=""):
        env = {
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "CALLS": str(calls),
            "FAIL_COMMAND": fail_command,
        }
        env.pop("HOST_PIP_INDEX_URL", None)
        if host_index is not None:
            env["HOST_PIP_INDEX_URL"] = host_index
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/dev-setup")],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        return result, calls.read_text().splitlines()

    return run


@pytest.mark.parametrize("host_index", [None, "", "test-index"])
def test_setup_uses_host_index_when_set(setup_runner, host_index):
    result, calls = setup_runner(host_index)
    assert result.returncode == 0, result.stderr
    expected = []
    if host_index:
        expected.append(f"-m pip config --user set global.index-url {host_index}")
    assert calls == expected + [
        "-m pip install --user -r requirements.txt",
        "manage.py migrate",
    ]


@pytest.mark.parametrize("failure", ["pip config", "pip install", "manage.py migrate"])
def test_setup_reports_failure_and_stops(setup_runner, failure):
    result, calls = setup_runner("test-index", failure)
    assert result.returncode != 0
    assert "Dev container setup failed" in result.stderr
    assert "README.md: Dev container on Windows" in result.stderr
    assert failure in calls[-1]


def test_devcontainer_passes_host_index_to_setup():
    config = json.loads((ROOT / ".devcontainer/devcontainer.json").read_text())
    assert config["remoteEnv"]["HOST_PIP_INDEX_URL"] == "${localEnv:PIP_INDEX_URL}"
    assert config["postCreateCommand"] == (
        "sudo chown vscode:vscode /home/vscode/.azure && bash scripts/dev-setup"
    )


def test_devcontainer_includes_pinned_azure_cli():
    config = json.loads((ROOT / ".devcontainer/devcontainer.json").read_text())
    assert config["features"]["ghcr.io/devcontainers/features/azure-cli:1"] == {
        "version": "2.93.0"
    }


def test_devcontainer_persists_azure_sign_in():
    compose = yaml.safe_load((ROOT / ".devcontainer/compose.yml").read_text())
    assert "azure-data:/home/vscode/.azure" in compose["services"]["app"]["volumes"]
    assert "azure-data" in compose["volumes"]
