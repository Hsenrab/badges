from django.db import transaction
from django.db.models import F

from shared.actions import action
from shared.records import stamp

from .models import Event, Item, Member


@action(kind="change", level="owner")
def record_completions(person, item, date, members):
    """Record one completion per member and report existing completions."""
    member_ids = list(dict.fromkeys(member.pk for member in members))
    with transaction.atomic():
        if not Item.objects.filter(pk=item.pk).exists():
            raise ValueError(f"Unknown item {item.pk}")
        found = Member.objects.select_for_update().in_bulk(member_ids)
        for member_id in member_ids:
            if member_id not in found:
                raise ValueError(f"Unknown member {member_id}")
            if found[member_id].left:
                raise ValueError(f"Member {member_id} has left")

        withdrawn = Event.objects.filter(
            type_id="WITHDRAWN",
            withdraws__type_id="COMPLETED",
            withdraws__member_id=F("member_id"),
            withdraws__item_id=F("item_id"),
        ).values("withdraws_id")
        previous = {}
        completions = (
            Event.objects.filter(
                member_id__in=member_ids, item_id=item.pk, type_id="COMPLETED"
            )
            .exclude(pk__in=withdrawn)
            .order_by("date", "pk")
        )
        for event in completions:
            previous.setdefault(event.member_id, event.date)

        events = []
        for member_id in member_ids:
            event = Event(
                member=found[member_id], item_id=item.pk, date=date, type_id="COMPLETED"
            )
            stamp(event, person)
            events.append(event)
        Event.objects.bulk_create(events)
        return {
            member_id: (
                f"already completed on {previous[member_id]}"
                if member_id in previous
                else None
            )
            for member_id in member_ids
        }
