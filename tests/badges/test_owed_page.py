import json
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from badges.members_import import apply_members_import
from badges.models import Event, Member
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
    return set(Event.objects.filter(type_id="PRESENTED").values_list("pk", flat=True))


def sign_in(client, role="owner"):
    session = client.session
    session["person_email"] = f"{role}@example.invalid"
    session.save()


def choices(response):
    return [
        choice["value"]
        for group in response.context["groups"]
        for choice in group["choices"]
    ]


def test_owed_page_groups_current_members_and_has_default_date(client, samples):
    sign_in(client)
    response = client.get(reverse("badges_owed"))
    assert response.status_code == 200
    groups = response.context["groups"]
    assert groups
    assert all(group["choices"] for group in groups)
    content = response.content.decode()
    assert "Badges owed" in content
    assert f'value="{timezone.localdate().isoformat()}"' in content
    assert 'type="checkbox" id="select-all"' in content
    assert f"{len(groups[0]['choices'])} owed" in content
    assert groups[0]["choices"][0]["member"].pk in content
    assert 'aria-current="page">Badges owed</a>' in content
    Member.objects.update(left=True)
    assert b"No badges owed." in client.get(reverse("badges_owed")).content


def test_selection_confirmation_cancel_and_success(client, samples):
    sign_in(client)
    url = reverse("badges_owed")
    selected = choices(client.get(url))[:2]
    response = client.post(url, {"pair": selected, "date": "2026-12-08"})
    assert response.status_code == 302
    confirm_url = response.url
    assert (
        set(Event.objects.filter(type_id="PRESENTED").values_list("pk", flat=True))
        == samples
    )
    confirmation = client.get(confirm_url)
    assert b"Mark badges as presented?" in confirmation.content
    assert b"2 badges on 08 Dec 26." in confirmation.content
    assert client.post(confirm_url, {"cancel": "1"}).url == url
    assert (
        set(Event.objects.filter(type_id="PRESENTED").values_list("pk", flat=True))
        == samples
    )
    assert client.get(confirm_url).url == url

    confirm_url = client.post(url, {"pair": selected, "date": "2026-12-08"}).url
    response = client.post(confirm_url, {"save": "1"}, follow=True)
    content = response.content.decode()
    assert content.index("2 badges marked presented") < content.index("<h1>")
    events = Event.objects.filter(type_id="PRESENTED").exclude(pk__in=samples)
    assert events.count() == 2
    assert set(events.values_list("member_id", "item_id")) == {
        (pair["member"], pair["badge"]) for pair in map(json.loads, selected)
    }
    assert all(event.date.isoformat() == "2026-12-08" for event in events)


def test_same_member_can_select_two_distinct_badges(client, samples):
    sign_in(client)
    url = reverse("badges_owed")
    values = choices(client.get(url))
    pairs = [json.loads(value) for value in values]
    same_member = next(
        pair["member"]
        for pair in pairs
        if sum(other["member"] == pair["member"] for other in pairs) > 1
    )
    selected = [
        value
        for value, pair in zip(values, pairs, strict=True)
        if pair["member"] == same_member
    ][:2]
    assert len({json.loads(value)["badge"] for value in selected}) == 2
    confirm_url = client.post(url, {"pair": selected, "date": "2026-12-08"}).url
    assert client.post(confirm_url, {"save": "1"}).url == url
    assert (
        Event.objects.filter(member_id=same_member, type_id="PRESENTED")
        .exclude(pk__in=samples)
        .count()
        == 2
    )


def test_stale_selection_and_independent_confirmation_tabs(client, samples):
    sign_in(client)
    url = reverse("badges_owed")
    selected = choices(client.get(url))
    first = client.post(url, {"pair": [selected[0]], "date": "2026-12-08"}).url
    second = client.post(url, {"pair": [selected[0]], "date": "2026-12-09"}).url
    assert first != second
    assert client.post(first, {"save": "1"}).url == url
    response = client.post(second, {"save": "1"}, follow=True)
    assert b"The selection has changed" in response.content
    assert (
        Event.objects.filter(type_id="PRESENTED").exclude(pk__in=samples).count() == 1
    )
    assert client.get(second).url == url
    response = client.post(
        url, {"pair": [selected[0]], "date": "2026-12-08"}, follow=True
    )
    assert b"The selection has changed" in response.content


def test_invalid_selection_and_view_only_access(client, samples):
    sign_in(client)
    url = reverse("badges_owed")
    selected = choices(client.get(url))[0]
    for data in (
        {"date": "2026-12-08"},
        {"pair": ["not json"], "date": "2026-12-08"},
        {"pair": [selected, selected], "date": "2026-12-08"},
        {"pair": [selected], "date": "not-a-date"},
    ):
        response = client.post(url, data, follow=True)
        assert b"Choose at least one owed badge and a valid date." in response.content
    confirm_url = client.post(url, {"pair": [selected], "date": "2026-12-08"}).url
    sign_in(client, "viewer")
    assert client.get(url).status_code == 403
    assert client.post(url, {}).status_code == 403
    assert client.get(confirm_url).status_code == 403
    assert client.post(confirm_url, {"save": "1"}).status_code == 403
    assert b"Badges owed</a>" not in client.get(reverse("badges_members")).content
    assert (
        set(Event.objects.filter(type_id="PRESENTED").values_list("pk", flat=True))
        == samples
    )
