from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from badges.members_import import apply_members_import
from badges.models import Event, Item, Member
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


def test_record_access_and_navigation(client, samples):
    sign_in(client, "viewer")
    assert b'href="/record/"' not in client.get("/").content
    assert b'href="/withdrawals/"' not in client.get("/").content
    assert client.get("/record/").status_code == 403
    assert client.post("/record/", {}).status_code == 403
    sign_in(client, "owner")
    assert b'href="/record/"' in client.get("/").content
    assert b'href="/withdrawals/"' not in client.get("/").content
    response = client.get("/record/")
    assert response.status_code == 200
    assert b'href="/withdrawals/"' in response.content
    assert b'href="/withdrawals/"' not in client.get("/members/AA_00000001/").content


def test_filter_selection_and_counting_completion_marks(client, samples):
    sign_in(client, "owner")
    item = Item.objects.get(pk="UMA_TA_A_GAME_OF_NO_NOISE")
    member = Member.objects.get(pk="AA_00000001")
    old = Event.objects.create(
        member=member, item=item, type_id="COMPLETED", date=date(2026, 1, 1)
    )
    Event.objects.create(
        member=member,
        item=item,
        type_id="WITHDRAWN",
        date=date(2026, 1, 2),
        withdraws=old,
    )
    Member.objects.filter(pk="KK_00000010").update(left=True)
    response = client.get(
        "/record/",
        {"theme": "TA", "search": "game of no noise", "item": item.pk, "change": "1"},
    )
    assert [choice.pk for choice in response.context["items"]] == [item.pk]
    assert response.context["item_count"] == 1
    assert (
        f"Showing 1 of {response.context['total_item_count']}".encode()
        in response.content
    )
    assert f"TA \u2014 {item.minutes} minutes".encode() in response.content
    picker = response.content.split(b'<form method="get"', 1)[1].split(b"</form>", 1)[0]
    assert b"csrfmiddlewaretoken" not in picker
    response = client.get("/record/", {"item": item.pk})
    assert response.context["form"]["date"].value() == timezone.localdate()
    assert b"AA_00000001" in response.content
    assert b"KK_00000010" not in response.content
    assert b"AA_00000001<small>already completed:" not in response.content
    Event.objects.create(
        member=member, item=item, type_id="COMPLETED", date=date(2026, 2, 1)
    )
    response = client.get("/record/", {"item": item.pk})
    assert (
        b"AA_00000001<small>already completed: A game of no noise</small>"
        in response.content
    )
    response = client.get("/record/", {"theme": "KM", "search": "game of no noise"})
    assert not response.context["items"]
    assert response.context["item_count"] == 0
    assert (
        f"Showing 0 of {response.context['total_item_count']}".encode()
        in response.content
    )
    assert b"Nothing matches" in response.content
    response = client.get("/record/", {"search": "backwoods cooking"})
    part = next(item for item in response.context["items"] if item.kind_id == "IBP")
    assert part.parent.theme_id.encode() in response.content


def test_type_time_theme_and_name_filters_work_together(client, samples):
    sign_in(client, "owner")
    Item.objects.create(
        id="SHORT_TA", name="Meeting short", kind_id="UMA", theme_id="TA", minutes=15
    )
    Item.objects.create(
        id="LONG_TA", name="Meeting long", kind_id="UMA", theme_id="TA", minutes=16
    )
    Item.objects.create(
        id="SHORT_KM", name="Meeting other", kind_id="UMA", theme_id="KM", minutes=15
    )
    Item.objects.create(id="TIMED_PART", name="Meeting part", kind_id="SBP", minutes=15)
    Item.objects.create(id="UNTIMED_PART", name="Meeting part", kind_id="IBP")

    response = client.get("/record/", {"search": "Meeting"})
    assert {item.pk for item in response.context["items"]} >= {
        "SHORT_TA",
        "LONG_TA",
        "SHORT_KM",
        "TIMED_PART",
        "UNTIMED_PART",
    }
    assert b"Only activities with a time are shown" not in response.content
    response = client.get("/record/", {"search": "Meeting", "kind": ["SBP", "IBP"]})
    assert {item.pk for item in response.context["items"]} == {
        "TIMED_PART",
        "UNTIMED_PART",
    }
    response = client.get("/record/", {"search": "Meeting", "minutes": "15"})
    assert {item.pk for item in response.context["items"]} == {
        "SHORT_TA",
        "SHORT_KM",
        "TIMED_PART",
    }
    assert b"Only activities with a time are shown" in response.content
    response = client.get(
        "/record/", {"theme": "TA", "kind": "UMA", "minutes": "15", "search": "Meeting"}
    )
    assert [item.pk for item in response.context["items"]] == ["SHORT_TA"]
    assert response.context["item_count"] == 1
    assert (
        f"Showing 1 of {response.context['total_item_count']}".encode()
        in response.content
    )
    assert b"Take Action, UMA, up to 15 minutes" in response.content


@pytest.mark.parametrize("minutes", ["15", "30", "60"])
def test_time_filter_is_inclusive(client, samples, minutes):
    sign_in(client, "owner")
    Item.objects.create(
        id="BOUNDARY", name="Boundary", kind_id="UMA", minutes=int(minutes)
    )
    Item.objects.create(
        id="OVER", name="Boundary", kind_id="UMA", minutes=int(minutes) + 1
    )
    response = client.get("/record/", {"search": "Boundary", "minutes": minutes})
    assert [item.pk for item in response.context["items"]] == ["BOUNDARY"]
    assert f'<option value="{minutes}" selected>'.encode() in response.content


def test_filters_and_hidden_selection_survive_picker_and_invalid_save(client, samples):
    sign_in(client, "owner")
    selected = "UMA_TA_A_GAME_OF_NO_NOISE"
    params = {
        "theme": "KM",
        "search": "camp",
        "kind": ["SBP", "IBP"],
        "minutes": "30",
        "item": selected,
    }
    response = client.get("/record/", {**params, "change": "1"})
    assert response.context["selected_ids"] == {selected}
    assert (
        f'<input type="hidden" name="item" value="{selected}">'.encode()
        in response.content
    )
    for kind, label in (("SBP", "Skills Builder"), ("IBP", "Interest Badge")):
        assert (
            f'name="kind_{kind}" value="1" checked aria-label="{label}"'.encode()
            in response.content
        )
    assert response.context["active_filters"] == [
        "Search: camp",
        "Know Myself",
        "SB",
        "IB",
        "up to 30 minutes",
    ]
    assert (
        f'<input type="hidden" name="chosen" value="{selected}">'.encode()
        in response.content
    )
    cleared = client.get("/record/", {"change": "1", "item": selected})
    assert cleared.context["selected_ids"] == {selected}
    assert not cleared.context["active_filters"]
    assert cleared.context["item_count"] == cleared.context["total_item_count"]
    response = client.get("/record/", params)
    for name, value in (
        ("theme", "KM"),
        ("q", "camp"),
        ("minutes", "30"),
        ("kind", "SBP"),
        ("kind", "IBP"),
    ):
        assert (
            f'<input type="hidden" name="{name}" value="{value}">'.encode()
            in response.content
        )
    response = client.post("/record/", {**params, "date": "invalid"})
    assert response.context["selected_ids"] == {selected}
    assert response.context["kinds"] == ["SBP", "IBP"]
    assert response.context["minutes"] == "30"
    response = client.get("/record/", {**params, "change": "1", "remove": selected})
    assert not response.context["selected_ids"]
    assert response.context["kinds"] == ["SBP", "IBP"]
    assert response.context["minutes"] == "30"


def test_filter_choices_do_not_add_queries(client, samples):
    sign_in(client, "owner")
    with CaptureQueriesContext(connection) as unfiltered:
        client.get("/record/")
    with CaptureQueriesContext(connection) as filtered:
        client.get(
            "/record/",
            {"theme": "TA", "search": "game", "kind": ["UMA", "SBP"], "minutes": "15"},
        )
    assert len(unfiltered) == len(filtered)


def test_save_three_members_feedback_and_progress(client, samples):
    sign_in(client, "owner")
    item = Item.objects.get(pk="UMA_TA_A_GAME_OF_NO_NOISE")
    ids = ["AA_00000001", "BB_00000002", "HH_00000008"]
    before = {
        member: client.get(f"/members/{member}/").context["report"] for member in ids
    }
    response = client.post(
        "/record/", {"item": item.pk, "date": "2026-12-01", "members": ids}
    )
    assert response.status_code == 302
    response = client.get(response.url)
    assert b"Recorded 3 completions." in response.content
    assert response.content.count(b"Recorded 3 completions.") == 1
    assert response.content.index(b"message-box") < response.content.index(b"<h1>")
    assert b"Recorded 3 completions." not in client.get("/record/").content
    assert response.context["selected"] == []
    for member in ids:
        after = client.get(f"/members/{member}/").context["report"]
        old_theme = next(
            t for t in before[member].themes if t.progress.theme.pk == "TA"
        )
        new_theme = next(t for t in after.themes if t.progress.theme.pk == "TA")
        assert (
            new_theme.progress.uma_minutes
            == old_theme.progress.uma_minutes + item.minutes
        )
    response = client.post(
        "/record/",
        {"item": item.pk, "date": "2026-12-02", "members": [ids[0]]},
        follow=True,
    )
    assert b"Recorded 1 completion." in response.content
    assert (
        b"AA_00000001, A game of no noise: already completed on 1 Dec 2026"
        in response.content
    )


def test_record_page_query_count_does_not_grow_with_members(client, samples):
    sign_in(client, "owner")
    params = {"item": "UMA_TA_A_GAME_OF_NO_NOISE"}
    with CaptureQueriesContext(connection) as many:
        client.get("/record/", params)
    Member.objects.exclude(pk="AA_00000001").update(left=True)
    with CaptureQueriesContext(connection) as one:
        client.get("/record/", params)
    assert len(many) == len(one)


def test_choose_filter_remove_and_record_several_activities(client, samples):
    sign_in(client, "owner")
    items = ["UMA_TA_A_GAME_OF_NO_NOISE", "UMA_TA_A_MOMENT_IN_TIME"]
    members = ["AA_00000001", "BB_00000002", "HH_00000008"]
    Event.objects.create(
        member_id=members[1],
        item_id=items[0],
        type_id="COMPLETED",
        date=date(2026, 12, 1),
    )
    response = client.get("/record/", {"search": "moment in time", "item": items})
    assert [item.pk for item in response.context["items"]] == [items[1]]
    assert response.context["selected_ids"] == set(items)
    assert (
        f'<input type="hidden" name="item" value="{items[0]}">'.encode()
        in response.content
    )
    bb = next(
        member for member in response.context["members"] if member.pk == members[1]
    )
    assert [item.pk for item in bb.completed_items] == [items[0]]
    assert b'class="change-link">Change' in response.content
    response = client.get(
        "/record/",
        {"search": "moment in time", "item": items, "change": "1"},
    )
    assert b"Update chosen activities" in response.content
    assert b"Save completions" in response.content
    response = client.get(
        "/record/", {"search": "moment in time", "item": items, "remove": items[0]}
    )
    assert response.context["selected_ids"] == {items[1]}

    before = Event.objects.count()
    response = client.get(
        "/record/",
        {
            "search": "moment in time",
            "item": items,
        },
    )
    assert response.context["selected_ids"] == set(items)
    assert Event.objects.count() == before

    response = client.post(
        "/record/",
        {"action": "save", "item": items, "date": "2026-12-02", "members": members},
        follow=True,
    )
    assert b"Recorded 6 completions." in response.content
    assert (
        b"BB_00000002, A game of no noise: already completed on 1 Dec 2026"
        in response.content
    )
    assert (
        Event.objects.filter(
            member_id__in=members, item_id__in=items, date=date(2026, 12, 2)
        ).count()
        == 6
    )


def test_record_page_query_count_does_not_grow_with_activities(client, samples):
    sign_in(client, "owner")
    items = ["UMA_TA_A_GAME_OF_NO_NOISE", "UMA_TA_A_MOMENT_IN_TIME"]
    with CaptureQueriesContext(connection) as one:
        client.get("/record/", {"item": items[:1]})
    with CaptureQueriesContext(connection) as many:
        client.get("/record/", {"item": items})
    assert len(one) == len(many)


def test_shared_picker_filter_clear_and_error_summary(client, samples):
    sign_in(client, "owner")
    selected = "UMA_TA_A_GAME_OF_NO_NOISE"
    params = {
        "picker": "activities",
        "chosen": selected,
        "q": "moment in time",
        "theme": "TA",
        "kind_UMA": "1",
        "minutes": "30",
        "change": "1",
    }
    response = client.get("/record/", params)
    assert response.context["selected_ids"] == {selected}
    assert b'class="filter-bar"' in response.content
    assert b'class="card pick-list__choices"' in response.content
    assert response.content.index(
        b'name="change" value="1" hidden'
    ) < response.content.index(b'id="activities-clear"')
    assert f'name="chosen" value="{selected}"'.encode() in response.content
    assert b'aria-label="UMA"' in response.content
    response = client.get("/record/", {**params, "clear": "1"})
    assert response.context["selected_ids"] == {selected}
    assert not response.context["active_filters"]
    response = client.post(
        "/record/", {"item": selected, "date": "invalid", "members": []}
    )
    assert b'class="error-summary"' in response.content
    assert b'href="#id_date"' in response.content
    assert b'href="#id_members"' in response.content
    assert b'aria-describedby="member-errors"' in response.content


def test_record_page_rejects_member_who_has_left(client, samples):
    sign_in(client, "owner")
    Member.objects.filter(pk="BB_00000002").update(left=True)
    before = Event.objects.count()
    response = client.post(
        "/record/",
        {
            "item": "UMA_TA_A_GAME_OF_NO_NOISE",
            "date": "2026-12-01",
            "members": ["AA_00000001", "BB_00000002"],
        },
    )
    assert response.context["form"].errors["members"]
    assert Event.objects.count() == before


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"item": "GAC", "date": "2026-12-01", "members": ["AA_00000001"]},
        {"item": [], "date": "2026-12-01", "members": ["AA_00000001"]},
        {
            "item": ["UMA_TA_A_GAME_OF_NO_NOISE", "UNKNOWN"],
            "date": "2026-12-01",
            "members": ["AA_00000001"],
        },
        {
            "item": "UMA_TA_A_GAME_OF_NO_NOISE",
            "date": "bad",
            "members": ["AA_00000001"],
        },
        {"item": "UMA_TA_A_GAME_OF_NO_NOISE", "date": "2026-12-01", "members": []},
        {
            "item": "UMA_TA_A_GAME_OF_NO_NOISE",
            "date": "2026-12-01",
            "members": ["ZZ_00000000"],
        },
    ],
)
def test_invalid_submission_records_nothing(client, samples, values):
    sign_in(client, "owner")
    before = Event.objects.count()
    response = client.post("/record/", values)
    assert response.status_code == 200
    assert response.context["form"].errors
    assert b"errorlist" in response.content
    assert Event.objects.count() == before
