import json

import pytest
from django.contrib.staticfiles import finders
from django.utils.html import escape

pytestmark = pytest.mark.area_badges


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("email", "level"),
    [("owner@example.invalid", "Owner"), ("viewer@example.invalid", "View only")],
)
def test_home(client, email, level):
    client.post("/dev/people/", {"email": email})
    response = client.get("/")
    title = json.loads(r'''"Badge Tracker"''')

    assert response.status_code == 200
    assert escape(title) in response.content.decode()
    assert email.encode() in response.content
    assert level.encode() in response.content
    assert b'href="/dev/people/"' in response.content
    assert b'href="/example/"' in response.content
    assert b'href="/static/shared/style.css"' in response.content
    assert b'href="/static/app.css"' in response.content


@pytest.mark.django_db
def test_home_without_stand_in(client, settings):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    settings.DEVELOPMENT = False

    response = client.get("/")
    assert response.status_code == 200
    assert b'href="/dev/people/"' not in response.content
    assert b'href="/example/"' not in response.content


def test_stylesheets_are_discoverable():
    for path in (
        "shared/style.css",
        "shared/tokens.css",
        "shared/base.css",
        "shared/print.css",
        "app.css",
    ):
        assert finders.find(path)
