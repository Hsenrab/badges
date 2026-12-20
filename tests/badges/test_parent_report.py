from datetime import date
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection

from badges.members_import import apply_members_import
from badges.models import Theme
from shared.access.models import Person
from shared.import_export import read_csv_files

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]
SAMPLES = Path(__file__).resolve().parents[2] / "sample-data"


@pytest.fixture
def samples():
    owner = Person.objects.get(email="owner@example.invalid")
    files = read_csv_files(
        [
            SimpleUploadedFile(path.name, path.read_bytes())
            for path in sorted(SAMPLES.glob("Export_*.csv"))
        ]
    )
    apply_members_import(owner, files, "add")


def sign_in(client, role):
    session = client.session
    session["person_email"] = f"{role}@example.invalid"
    session.save()


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_parent_report_title_theme_order_and_access(client, samples, monkeypatch, role):
    monkeypatch.setattr("badges.views.timezone.localdate", lambda: date(2026, 12, 1))
    sign_in(client, role)
    response = client.get("/members/GG_00000007/report/")
    assert response.status_code == 200
    content = response.content.decode()
    assert "Programme Record GG_00000007 Dec-26" in content
    names = [
        "Know Myself",
        "Have Adventures",
        "Be Well",
        "Express Myself",
        "Skills For My Future",
        "Take Action",
    ]
    assert [content.index(name) for name in names] == sorted(
        content.index(name) for name in names
    )
    assert content.count("Interest Badges") == 6
    assert content.count("Skills Builders") == 6
    assert content.count("UMA minutes (240 needed)") == 6
    assert content.count(">Complete</span>") == 12
    assert client.get("/members/ZZ_00000000/report/").status_code == 404


def test_parent_report_started_badges_minutes_and_colour(client, samples):
    sign_in(client, "viewer")
    content = client.get("/members/JJ_00000009/report/").content.decode()
    assert content.count(">1/3</span>") == 3
    assert content.count('opacity="0.25"') == 3

    content = client.get("/members/FF_00000006/report/").content.decode()
    express = content.split("<span>Express Myself</span>")[1].split("</table>")[0]
    assert 'width="100%" height="100%" fill="#f35aba"' in express
    assert ">445</span>" in express

    Theme.objects.filter(pk="EM").update(colour="#123456")
    content = client.get("/members/FF_00000006/report/").content.decode()
    express = content.split("<span>Express Myself</span>")[1].split("</table>")[0]
    assert 'fill="#123456"' in express


def test_parent_report_fixed_query_count_and_inactive_access(
    client, samples, django_assert_num_queries
):
    sign_in(client, "viewer")
    with django_assert_num_queries(6):
        assert client.get("/members/AA_00000001/report/").status_code == 200
    with django_assert_num_queries(6):
        assert client.get("/members/GG_00000007/report/").status_code == 200
    Person.objects.filter(email="viewer@example.invalid").update(active=False)
    assert client.get("/members/GG_00000007/report/").status_code == 403
    assert client.get("/members/ZZ_00000000/report/").status_code == 403


def test_migration_populates_blank_colours_without_overwriting_existing():
    Theme.objects.create(code="KM", name="Know Myself")
    Theme.objects.create(code="HA", name="Have Adventures", colour="#123456")
    migration = import_module("badges.migrations.0003_theme_colours")
    migration.set_theme_colours(apps, SimpleNamespace(connection=connection))
    assert Theme.objects.get(pk="KM").colour == "#00a6e3"
    assert Theme.objects.get(pk="HA").colour == "#123456"
