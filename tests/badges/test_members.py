from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from badges.models import Event, EventType, Item, Member

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]


@pytest.mark.parametrize(
    "member_id",
    ["A_21EE83B6", "av_21EE83B6", "AV_21ee83B6", "AV_21EE83B", "AV_21EE83B6\n"],
)
def test_member_id_format(member_id):
    with pytest.raises(ValidationError):
        Member(id=member_id).full_clean()

    member = Member(id="AV_21EE83B6")
    member.full_clean()
    member.save()
    assert not member.left


def test_event_references_and_append_only():
    assert set(EventType.objects.values_list("code", flat=True)) == {
        "COMPLETED",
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
    Event.objects.create(
        member=member,
        type_id="WITHDRAWN",
        item=item,
        date=date(2026, 1, 3),
        withdraws=first,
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
