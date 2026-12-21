from datetime import date

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from badges.models import Event, Item, Member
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
    assert b"completed 2026-01-01" in response.content
    assert b"withdrawn 2026-01-03" in response.content
    assert b"owner@example.invalid" in response.content
    assert (
        response.content.index(b"withdrawn 2026-01-06")
        < response.content.index(b"withdrawn 2026-01-04")
        < response.content.index(b"withdrawn 2026-01-03")
    )


def test_withdrawals_are_owner_only_and_empty_list_is_clear(client):
    sign_in(client, "viewer")
    assert client.get("/withdrawals/").status_code == 403

    sign_in(client, "owner")
    response = client.get("/withdrawals/")
    assert response.status_code == 200
    assert b"No withdrawn completions" in response.content
