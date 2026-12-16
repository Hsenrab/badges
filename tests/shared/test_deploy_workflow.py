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
