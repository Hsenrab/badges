import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from config.app_settings import APP_NAME
from shared import areas

pytestmark = pytest.mark.area_checks


def collect(test_file, *options):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(Path(__file__).resolve().parents[2] / "pytest.ini"),
            "-p",
            "shared.areas",
            "--collect-only",
            "-q",
            *options,
            str(test_file),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_unknown_marker_fails(tmp_path, pytestconfig):
    marker = "area_unknown"
    while marker in pytestconfig.test_areas:
        marker += "_"
    test_file = tmp_path / "test_unknown.py"
    test_file.write_text(f"import pytest\n@pytest.mark.{marker}\ndef test_it(): pass\n")
    result = collect(test_file)
    assert result.returncode != 0
    assert marker in result.stdout + result.stderr


@pytest.mark.parametrize("missing", [f"{APP_NAME}.areas", "some_dependency"])
def test_missing_registry_fallback(monkeypatch, missing):
    def missing_module(name):
        raise ModuleNotFoundError(name=missing)

    monkeypatch.setattr(areas, "import_module", missing_module)
    config = Mock()
    if missing != f"{APP_NAME}.areas":
        with pytest.raises(ModuleNotFoundError):
            areas.pytest_configure(config)
    else:
        areas.pytest_configure(config)
        assert f"area_{APP_NAME}" in config.test_areas


def test_require_area_lists_unlabelled_tests(tmp_path):
    test_file = tmp_path / "test_unlabelled.py"
    test_file.write_text(
        "import pytest\n"
        "@pytest.mark.django_db\n"
        "def test_first(): pass\n"
        "def test_second(): pass\n"
        "@pytest.mark.area_access\n"
        "def test_labelled(): pass\n"
    )
    assert collect(test_file).returncode == 0
    result = collect(test_file, "--require-area")
    assert result.returncode != 0
    assert "test_first" in result.stderr
    assert "test_second" in result.stderr
    assert "test_labelled" not in result.stderr


def test_app_area_on_module_labels_tests(tmp_path):
    test_file = tmp_path / "test_app_area.py"
    test_file.write_text(
        f"import pytest\npytestmark = pytest.mark.area_{APP_NAME}\n"
        "class TestGroup:\n"
        "    def test_it(self): pass\n"
    )
    assert collect(test_file, "--require-area").returncode == 0


def test_starter_only_still_requires_an_area(tmp_path):
    test_file = tmp_path / "test_starter_only.py"
    test_file.write_text(
        "import pytest\n@pytest.mark.starter_only\ndef test_it(): pass\n"
    )
    result = collect(test_file, "--require-area", "-m", "starter_only")
    assert result.returncode != 0
    assert "test_it" in result.stderr
