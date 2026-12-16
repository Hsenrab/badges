import os
import subprocess
import sys

import pytest

from shared.access.models import Person

pytestmark = pytest.mark.area_access


@pytest.mark.django_db
def test_choose_and_switch_people(client):
    people = list(Person.objects.order_by("email"))
    assert [
        (person.email, person.level, person.provider_account_id) for person in people
    ] == [
        ("owner@example.invalid", Person.Level.OWNER, ""),
        ("viewer@example.invalid", Person.Level.VIEW_ONLY, ""),
    ]
    assert all(person.active for person in people)
    assert client.get("/").url == "/dev/people/"
    response = client.get("/dev/people/")
    assert b"Owner" in response.content
    assert b"View only" in response.content
    assert b"/static/shared/style.css" in response.content

    for person in people:
        assert client.post("/dev/people/", {"email": person.email}).url == "/"
        assert client.get("/").status_code == 200
        assert client.session["person_email"] == person.email


@pytest.mark.django_db
def test_no_access_for_unknown_or_inactive_person(client):
    assert (
        client.post("/dev/people/", {"email": "unknown@example.invalid"}).status_code
        == 403
    )
    session = client.session
    session["person_email"] = "unknown@example.invalid"
    session.save()
    response = client.get("/")
    assert response.status_code == 403
    assert b"No access" in response.content
    assert b"/static/shared/style.css" in response.content

    person = Person.objects.get(email="owner@example.invalid")
    client.post("/dev/people/", {"email": person.email})
    person.active = False
    person.save()
    assert client.get("/").status_code == 403
    assert client.post("/dev/people/", {"email": person.email}).status_code == 403


@pytest.mark.parametrize("site_name", ["example", ""])
def test_stand_in_refuses_azure(site_name):
    env = {**os.environ, "DJANGO_DEVELOPMENT": "1", "WEBSITE_SITE_NAME": site_name}
    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "The dev stand-in cannot run on Azure App Service" in result.stderr


def test_stand_in_requires_development():
    env = os.environ.copy()
    env.pop("DJANGO_DEVELOPMENT", None)
    env.pop("WEBSITE_SITE_NAME", None)
    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "The dev stand-in requires DJANGO_DEVELOPMENT=1" in result.stderr


@pytest.mark.parametrize("development", [False, True])
def test_stand_in_denies_access_on_azure(client, settings, development):
    settings.DEVELOPMENT = development
    settings.AZURE = True
    assert client.get("/dev/people/").status_code == 403
    assert (
        client.post("/dev/people/", {"email": "owner@example.invalid"}).status_code
        == 403
    )
    assert client.get("/").status_code == 403
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.content == b"ok"
