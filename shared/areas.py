from importlib import import_module

import pytest

from config.app_settings import APP_NAME

AREAS = ("access", "actions", "checks", "database", "example", "pages")


def pytest_addoption(parser):
    parser.addoption("--require-area", action="store_true", help="Require a test area")


def pytest_configure(config):
    registry = f"{APP_NAME}.areas"
    try:
        app_areas = import_module(registry).AREAS
    except ModuleNotFoundError as exc:
        if exc.name != registry:
            raise
        app_areas = (APP_NAME,)
    config.test_areas = tuple(f"area_{area}" for area in (*AREAS, *app_areas))
    for marker in config.test_areas:
        config.addinivalue_line("markers", f"{marker}: test area")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--require-area"):
        missing = [
            item.nodeid
            for item in items
            if not any(item.get_closest_marker(area) for area in config.test_areas)
        ]
        if missing:
            raise pytest.UsageError(
                "Tests without an area label:\n" + "\n".join(missing)
            )
