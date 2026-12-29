from datetime import date

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from badges.members import withdraw_events
from badges.members_import import COMPLETIONS, apply_members_import
from badges.models import Event, Item, Member
from badges.recording import record_completions
from shared.access.models import Person

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]


def sign_in(client, role):
    session = client.session
    session["person_email"] = f"{role}@example.invalid"
    session.save()


def add_withdrawal(owner, member, item, completed_on, withdrawn_on):
    completion = Event.objects.create(
        member=member,
        item=item,
        type_id="COMPLETED",
        date=date.fromisoformat(completed_on),
    )
    return Event.objects.create(
        member=member,
        item=item,
        type_id="WITHDRAWN",
        date=date.fromisoformat(withdrawn_on),
        withdraws=completion,
        created_by=owner,
        changed_by=owner,
    )


def test_withdrawals_show_member_part_dates_and_actor_newest_first(client):
    sign_in(client, "owner")
    owner = Person.objects.get(email="owner@example.invalid")
    member = Member.objects.create(id="AV_00000001")
    badge = Item.objects.create(id="IB_TEST", name="Camping Badge", kind_id="IB")
    part = Item.objects.create(
        id="IBP_TEST_01", name="", kind_id="IBP", parent=badge, sort_order=1
    )
    add_withdrawal(owner, member, part, "2026-01-01", "2026-01-03")

    with CaptureQueriesContext(connection) as one_withdrawal:
        client.get("/withdrawals/")

    add_withdrawal(owner, member, part, "2026-01-02", "2026-01-04")
    add_withdrawal(owner, member, part, "2026-01-05", "2026-01-06")
    with CaptureQueriesContext(connection) as several_withdrawals:
        response = client.get("/withdrawals/")

    assert response.status_code == 200
    assert len(one_withdrawal) == len(several_withdrawals)
    assert b'<a href="/members/AV_00000001/">AV_00000001</a>' in response.content
    assert b"Camping Badge: Part 1" in response.content
    assert b">01 Jan 26</time>" in response.content
    assert b"</span>03 Jan 26</time>" in response.content
    assert b"owner@example.invalid" in response.content
    assert (
        response.content.index(b"</span>06 Jan 26</time>")
        < response.content.index(b"</span>04 Jan 26</time>")
        < response.content.index(b"</span>03 Jan 26</time>")
    )


def test_withdrawal_and_completion_dates_use_shared_format(client):
    sign_in(client, "owner")
    owner = Person.objects.get(email="owner@example.invalid")
    member = Member.objects.create(id="AV_00000001")
    item = Item.objects.create(id="UMA_TEST", name="Activity", kind_id="UMA")
    add_withdrawal(owner, member, item, "2026-12-08", "2026-12-08")

    content = client.get("/withdrawals/").content.decode()
    assert (
        '<time datetime="2026-12-08"><span class="visually-hidden">'
        "Withdrawn </span>08 Dec 26</time>" in content
    )
    assert 'Completed <time datetime="2026-12-08">08 Dec 26</time>' in content


def test_withdrawn_presentations_are_labelled_presented(client):
    sign_in(client, "owner")
    owner = Person.objects.get(email="owner@example.invalid")
    member = Member.objects.create(id="AV_00000001")
    badge = Item.objects.create(id="IB_TEST", name="Camping Badge", kind_id="IB")
    presented = Event.objects.create(
        member=member,
        item=badge,
        type_id="PRESENTED",
        date="2026-12-08",
    )
    Event.objects.create(
        member=member,
        item=badge,
        type_id="WITHDRAWN",
        date="2026-12-09",
        withdraws=presented,
        created_by=owner,
        changed_by=owner,
    )

    content = client.get("/withdrawals/").content.decode()

    assert "Camping Badge" in content
    assert 'Presented <time datetime="2026-12-08">08 Dec 26</time>' in content


def test_withdrawals_of_recorded_and_imported_completions(client, monkeypatch):
    sign_in(client, "owner")
    owner = Person.objects.get(email="owner@example.invalid")
    other_owner = Person.objects.create(email="other@example.invalid", level="owner")
    member = Member.objects.create(id="AV_00000001")
    recorded_item = Item.objects.create(
        id="UMA_APP", name="App activity", kind_id="UMA"
    )
    imported_item = Item.objects.create(
        id="UMA_IMPORT", name="Imported activity", kind_id="UMA"
    )
    record_completions(owner, recorded_item, date(2026, 1, 1), [member])
    apply_members_import(
        owner,
        {
            COMPLETIONS: [
                {
                    "member_id": member.pk,
                    "activity_id": imported_item.pk,
                    "completion_date": "2026-02-01",
                }
            ]
        },
        "add",
    )
    imported = Event.objects.get(item=imported_item, type_id="COMPLETED")
    recorded = Event.objects.get(item=recorded_item, type_id="COMPLETED")

    monkeypatch.setattr("badges.members.timezone.localdate", lambda: date(2026, 4, 1))
    withdraw_events(other_owner, member.pk, [imported.pk])
    monkeypatch.setattr("badges.members.timezone.localdate", lambda: date(2026, 3, 1))
    withdraw_events(owner, member.pk, [recorded.pk])

    response = client.get("/withdrawals/")
    assert response.status_code == 200
    entries = response.content.split(b"<li>")[1:]
    assert len(entries) == 2
    for entry, withdrawal, activity, completed, actor in (
        (entries[0], b"01 Apr 26", b"Imported activity", b"01 Feb 26", b"other"),
        (entries[1], b"01 Mar 26", b"App activity", b"01 Jan 26", b"owner"),
    ):
        assert (
            entry.index(withdrawal)
            < entry.index(b"<strong>" + activity + b"</strong>")
            < entry.index(b'<a href="/members/AV_00000001/">AV_00000001</a>')
            < entry.index(b"Completed")
            < entry.index(completed)
            < entry.index(b"by " + actor + b"@example.invalid")
        )
        assert b";" not in entry


def test_withdrawals_are_owner_only_and_empty_list_is_clear(client):
    sign_in(client, "viewer")
    assert client.get("/withdrawals/").status_code == 403

    sign_in(client, "owner")
    response = client.get("/withdrawals/")
    assert response.status_code == 200
    assert b"No withdrawn completions" in response.content
