import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.area_checks

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/update-from-starter.sh"


@pytest.fixture
def update_app(tmp_path):
    starter = tmp_path / "starter"
    starter.mkdir()
    app = tmp_path / "app"
    (app / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, app / "scripts/update-from-starter.sh")
    for repo in (starter, app):
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(starter), "commit", "-qm", "Initial", "--allow-empty"],
        check=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
        },
    )
    (app / ".copier-answers.yml").write_text(
        f"_src_path: '{starter}'\n_commit: v1.0.0\n"
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    python = bin_dir / "python"
    python.write_text(
        '#!/bin/sh\nif [ "$1" = "-m" ] && [ "$2" = "copier" ]; then\n'
        '  shift 2\n  exec "$COPIER_STUB" "$@"\nfi\nexec "$REAL_PYTHON" "$@"\n'
    )
    python.chmod(0o755)
    copier = bin_dir / "copier-stub"
    copier.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$COPIER_ARGS"\n')
    copier.chmod(0o755)
    args_file = tmp_path / "copier-args"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "COPIER_ARGS": str(args_file),
        "COPIER_STUB": str(copier),
        "REAL_PYTHON": sys.executable,
    }

    def run(*args):
        return subprocess.run(
            ["bash", str(app / "scripts/update-from-starter.sh"), *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    return starter, args_file, run


@pytest.mark.parametrize(
    "args",
    [
        ("--vcs-ref", "main"),
        ("--vcs-ref=HEAD",),
        ("-r", "v1.0.0^"),
        ("--vcs-ref=",),
        ("--vcs-ref", "v1.0.0", "-r", "main"),
        ("--prereleases",),
    ],
)
def test_rejects_non_release_refs_and_unsupported_options(update_app, args):
    _, args_file, run = update_app
    result = run(*args)
    assert result.returncode != 0
    assert not args_file.exists()


def test_uses_latest_existing_release_tag(update_app):
    starter, args_file, run = update_app
    for tag in ("v1.9.0", "v1.10.0", "v2.0.0-rc1", "other"):
        subprocess.run(["git", "-C", str(starter), "tag", tag], check=True)
    result = run("--defaults")
    assert result.returncode == 0, result.stderr
    assert "v1.0.0 -> v1.10.0" in result.stdout
    assert args_file.read_text().splitlines() == [
        "update",
        "--defaults",
        "--vcs-ref",
        "refs/tags/v1.10.0",
        ".",
    ]


def test_explicit_tag_must_exist(update_app):
    starter, args_file, run = update_app
    assert run().returncode != 0
    subprocess.run(["git", "-C", str(starter), "tag", "v1.0.0"], check=True)
    assert run("--vcs-ref", "v2.0.0").returncode != 0
    assert not args_file.exists()
    result = run("--vcs-ref=v1.0.0")
    assert result.returncode == 0, result.stderr
    assert "refs/tags/v1.0.0" in args_file.read_text()


def test_metadata_import_is_not_shadowed_by_app_package(update_app):
    starter, _, run = update_app
    subprocess.run(["git", "-C", str(starter), "tag", "v1.0.0"], check=True)
    app = starter.parent / "app"
    package = app / "yaml"
    package.mkdir()
    (package / "__init__.py").write_text("")

    result = run("--vcs-ref", "v1.0.0")
    assert result.returncode == 0, result.stderr
    assert "Starter version: v1.0.0 -> v1.0.0" in result.stdout


@pytest.mark.parametrize("conflict", [False, True])
def test_checks_conflicts_after_updater_is_overwritten(update_app, conflict):
    starter, args_file, run = update_app
    subprocess.run(["git", "-C", str(starter), "tag", "v1.0.0"], check=True)
    app = args_file.parent / "app"
    if conflict:
        blob = subprocess.run(
            ["git", "-C", str(app), "hash-object", "-w", "--stdin"],
            input="conflict",
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        subprocess.run(
            ["git", "-C", str(app), "update-index", "--index-info"],
            input=f"100644 {blob} 1\tconflict.txt\n",
            text=True,
            check=True,
        )
    copier = args_file.parent / "bin/copier-stub"
    copier.write_text(
        "#!/bin/sh\nprintf '#!/bin/sh\\nexit 0\\n' > scripts/update-from-starter.sh\n"
    )

    result = run()
    assert (result.returncode != 0) == conflict, result.stderr
    if conflict:
        assert "Unresolved conflicts:\nconflict.txt" in result.stderr
