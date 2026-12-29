from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from badges.members import add_member, list_members
from badges.models import Event, EventType, Item, Member
from shared.access.models import Person
from shared.actions import NotAllowed

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]


@pytest.mark.parametrize(
    "member_id",
    [
        "av_21EE83B6",
        "AV_21ee83b6",
        "AV_21EE83B",
        "AV_21EE83B6\n",
        "ABCD_21EE83B6",
    ],
)
def test_member_id_format(member_id):
    with pytest.raises(ValidationError):
        Member(id=member_id).full_clean()

    member = Member(id="A_21EE83B6")
    member.full_clean()
    member.save()
    assert not member.left


@pytest.mark.parametrize("initials", ["A", "AV", "ABC"])
def test_member_id_accepts_one_to_three_initials(initials):
    member = Member(id=f"{initials}_21EE83B6")

    member.full_clean()


def test_add_member_uppercases_initials_and_stamps_owner(monkeypatch):
    owner = Person.objects.get(email="owner@example.invalid")
    monkeypatch.setattr("badges.members.secrets.token_hex", lambda _: "21ee83b6")

    member = add_member(owner, "av")

    assert member.id == "AV_21EE83B6"
    assert member.created_by == member.changed_by == owner
    assert member.created_at is not None
    assert member.changed_at is not None


def test_add_member_retries_colliding_code(monkeypatch):
    owner = Person.objects.get(email="owner@example.invalid")
    Member.objects.create(id="AV_21EE83B6")
    codes = iter(("21ee83b6", "abcdef01"))
    monkeypatch.setattr("badges.members.secrets.token_hex", lambda _: next(codes))

    member = add_member(owner, "AV")

    assert member.id == "AV_ABCDEF01"
    assert Member.objects.count() == 2


@pytest.mark.parametrize("initials", ["", "A1", "ABCD", "Ä", " A", None])
def test_add_member_rejects_invalid_initials(initials):
    owner = Person.objects.get(email="owner@example.invalid")

    with pytest.raises(ValueError, match="Initials must be 1 to 3 letters"):
        add_member(owner, initials)

    assert not Member.objects.exists()


def test_add_member_rejects_view_only_and_inactive_people():
    viewer = Person.objects.get(email="viewer@example.invalid")
    inactive_owner = Person.objects.get(email="owner@example.invalid")
    inactive_owner.active = False
    inactive_owner.save()

    with pytest.raises(NotAllowed):
        add_member(viewer, "AV")
    with pytest.raises(NotAllowed):
        add_member(inactive_owner, "AV")

    assert not Member.objects.exists()


def test_event_references_and_append_only():
    assert set(EventType.objects.values_list("code", flat=True)) == {
        "COMPLETED",
        "PRESENTED",
        "WITHDRAWN",
    }
    member = Member.objects.create(id="AV_21EE83B6")
    events = [
        Event(member=member, type_id="COMPLETED", item_id="GAC", date=date(2026, 1, 1)),
        Event(member=member, type_id="COMPLETED", item_id="GAC", date=date(2026, 1, 2)),
    ]
    Event.objects.bulk_create(events)
    assert events[0].reference == f"REC_{events[0].pk:06d}"
    assert events[1].reference == f"REC_{events[0].pk + 1:06d}"
    assert str(events[0]) == events[0].reference

    events[0].date = date(2026, 1, 3)
    with pytest.raises(ValueError):
        events[0].save()
    with pytest.raises(ValueError):
        events[0].delete()
    with pytest.raises(ValueError):
        Event.objects.filter(pk=events[0].pk).update(date=date(2026, 1, 3))
    with pytest.raises(ValueError):
        Event.objects.bulk_update([events[0]], ["date"])
    with pytest.raises(ValueError):
        Event.objects.bulk_create(
            [events[0]],
            update_conflicts=True,
            update_fields=["date"],
            unique_fields=["id"],
        )
    with pytest.raises(ValueError):
        Event.objects.filter(pk=events[0].pk).delete()
    with pytest.raises(IntegrityError), transaction.atomic():
        Event(
            pk=events[0].pk,
            member=member,
            type_id="COMPLETED",
            item_id="GAC",
            date=date(2026, 1, 3),
        ).save()
    assert Event.objects.get(pk=events[0].pk).date == date(2026, 1, 1)


def test_withdrawn_completions_do_not_count():
    member = Member.objects.create(id="AV_21EE83B6")
    other = Member.objects.create(id="BB_00000002")
    item = Item.objects.get(pk="GAC")
    first = Event.objects.create(
        member=member, type_id="COMPLETED", item=item, date=date(2026, 1, 1)
    )
    second = Event.objects.create(
        member=member, type_id="COMPLETED", item=item, date=date(2026, 1, 2)
    )
    Event.objects.create(
        member=other, type_id="COMPLETED", item=item, date=date(2026, 1, 1)
    )
    Event.objects.bulk_create(
        [
            Event(
                member=member,
                type_id="WITHDRAWN",
                item=item,
                date=date(2026, 1, 3),
                withdraws=first,
            )
        ]
    )
    Event.objects.create(
        member=member, type_id="WITHDRAWN", item=item, date=date(2026, 1, 4)
    )

    assert list(member.counting_completions()) == [second]
    assert other.counting_completions().count() == 1
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.create(
            member=member,
            type_id="COMPLETED",
            item=item,
            date=date(2026, 1, 5),
            withdraws=second,
        )


@pytest.mark.parametrize("method", ["save", "bulk_create", "full_clean"])
@pytest.mark.parametrize("mismatch", ["member", "item", "type"])
@pytest.mark.parametrize("event_type", ["COMPLETED", "PRESENTED"])
def test_withdrawal_must_target_matching_event(method, mismatch, event_type):
    member = Member.objects.create(id="AV_21EE83B6")
    other = Member.objects.create(id="BB_00000002")
    item = (
        Item.objects.get(pk="GAC")
        if event_type == "COMPLETED"
        else Item.objects.create(id="IB_TEST", kind_id="IB")
    )
    other_item = Item.objects.create(id="OTHER", kind_id=item.kind_id)
    target = Event.objects.create(
        member=member,
        type_id="WITHDRAWN" if mismatch == "type" else event_type,
        item=item,
        date=date(2026, 1, 1),
    )
    withdrawal = Event(
        member=other if mismatch == "member" else member,
        type_id="WITHDRAWN",
        item=other_item if mismatch == "item" else item,
        date=date(2026, 1, 2),
        withdraws=target,
    )
    with pytest.raises(ValidationError, match="same member and item"):
        if method == "bulk_create":
            Event.objects.bulk_create([withdrawal])
        elif method == "full_clean":
            withdrawal.full_clean()
        else:
            withdrawal.save()


def test_invalid_existing_withdrawals_do_not_hide_completions():
    member = Member.objects.create(id="AV_21EE83B6")
    other = Member.objects.create(id="BB_00000002")
    item = Item.objects.get(pk="GAC")
    other_item = Item.objects.create(id="OTHER", kind_id=item.kind_id)
    completion = Event.objects.create(
        member=member, type_id="COMPLETED", item=item, date=date(2026, 1, 1)
    )
    Event._base_manager.bulk_create(
        [
            Event(
                member=other,
                type_id="WITHDRAWN",
                item=item,
                date=date(2026, 1, 2),
                withdraws=completion,
            ),
            Event(
                member=member,
                type_id="WITHDRAWN",
                item=other_item,
                date=date(2026, 1, 2),
                withdraws=completion,
            ),
        ]
    )
    assert list(member.counting_completions()) == [completion]


def test_list_members_counts_completions_and_hides_left_members():
    person = Person.objects.get(email="viewer@example.invalid")
    member = Member.objects.create(id="AV_21EE83B6")
    Member.objects.create(id="BB_00000002")
    Member.objects.create(id="CC_00000003", left=True)
    item = Item.objects.get(pk="GAC")
    first = Event.objects.create(
        member=member, type_id="COMPLETED", item=item, date=date(2026, 1, 1)
    )
    Event.objects.create(
        member=member, type_id="COMPLETED", item=item, date=date(2026, 1, 2)
    )
    Event.objects.create(
        member=member,
        type_id="WITHDRAWN",
        item=item,
        date=date(2026, 1, 3),
        withdraws=first,
    )

    members = list(list_members(person))

    assert [member.id for member in members] == ["AV_21EE83B6", "BB_00000002"]
    assert members[0].completion_count == 1
    assert members[0].latest_completion_date == date(2026, 1, 2)
    assert members[1].completion_count == 0
    assert members[1].latest_completion_date is None
    person.active = False
    person.save()
    with pytest.raises(NotAllowed):
        list_members(person)
