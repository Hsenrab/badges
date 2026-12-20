from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone

from shared.actions import action
from shared.records import stamp

from .models import Event, Item, Member, Theme


@action(kind="read", level="owner")
def recording_page(person, theme="", search="", item_ids=()):
    """Find recordable items and current members' counting completions."""
    recordable = Item.objects.filter(kind_id__in=("UMA", "SBP", "IBP")).select_related(
        "parent", "theme", "parent__theme"
    )
    items = recordable
    if theme:
        items = items.filter(Q(theme_id=theme) | Q(parent__theme_id=theme))
    if search:
        items = items.filter(
            Q(name__icontains=search) | Q(parent__name__icontains=search)
        )
    items = list(items.order_by("name", "id"))
    selected = list(recordable.filter(pk__in=item_ids).order_by("name", "id"))
    members = []
    if selected:
        withdrawn = Event.objects.filter(
            type_id="WITHDRAWN",
            withdraws__type_id="COMPLETED",
            withdraws__member_id=F("member_id"),
            withdraws__item_id=F("item_id"),
        ).values("withdraws_id")
        completed = set(
            Event.objects.filter(item__in=selected, type_id="COMPLETED")
            .exclude(pk__in=withdrawn)
            .values_list("member_id", "item_id")
        )
        members = list(Member.objects.filter(left=False).order_by("id"))
        for member in members:
            member.completed_items = [
                item for item in selected if (member.pk, item.pk) in completed
            ]
    return {
        "themes": Theme.objects.order_by("sort_order", "code"),
        "items": items,
        "item_count": len(items),
        "selected": selected,
        "selected_ids": {item.pk for item in selected},
        "visible_ids": {item.pk for item in items},
        "members": members,
    }


@action(kind="read", level="view")
def completion_history(person, member):
    """List a member's completions, newest first, including withdrawn ones."""
    counting = member.counting_completions().filter(pk=OuterRef("pk"))
    completions = list(
        Event.objects.filter(member=member, type_id="COMPLETED")
        .select_related("item", "item__parent")
        .annotate(is_counting=Exists(counting))
        .order_by("-date", "-pk")
    )
    for completion in completions:
        completion.withdrawn = not completion.is_counting
    return completions


@action(kind="read", level="owner")
def withdrawable_completion(person, member_id, event_id):
    """Find a member's counting completion that can be withdrawn."""
    member = Member.objects.filter(pk=member_id).first()
    if member is None:
        return None
    return (
        member.counting_completions()
        .filter(pk=event_id)
        .select_related("item", "item__parent")
        .first()
    )


@action(kind="change", level="owner")
def withdraw_completion(person, member_id, event_id):
    """Record a withdrawal for one of a member's counting completions."""
    with transaction.atomic():
        member = Member.objects.select_for_update().filter(pk=member_id).first()
        completion = (
            member.counting_completions()
            .select_for_update()
            .filter(pk=event_id)
            .select_related("item")
            .first()
            if member
            else None
        )
        if completion is None:
            raise ValueError("Completion is no longer counting")
        withdrawal = Event(
            member=member,
            item=completion.item,
            type_id="WITHDRAWN",
            date=timezone.localdate(),
            withdraws=completion,
        )
        stamp(withdrawal, person)
        withdrawal.save()
    return withdrawal


@action(kind="change", level="owner")
def record_completions(person, item, date, members):
    """Record one completion per member and report existing completions."""
    members = list(members)
    if not members:
        if not Item.objects.filter(pk=item.pk).exists():
            raise ValueError(f"Unknown item {item.pk}")
        return {}
    result = record_many(person, [item], date, members)
    return {member_id: note for (member_id, _), note in result.items()}


@action(kind="change", level="owner")
def record_many(person, items, date, members):
    """Record each activity for each member and report existing completions."""
    item_ids = list(dict.fromkeys(item.pk for item in items))
    member_ids = list(dict.fromkeys(member.pk for member in members))
    with transaction.atomic():
        if not item_ids:
            raise ValueError("Choose at least one activity")
        if not member_ids:
            raise ValueError("Choose at least one member")
        found_items = Item.objects.in_bulk(item_ids)
        for item_id in item_ids:
            if item_id not in found_items:
                raise ValueError(f"Unknown item {item_id}")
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
                member_id__in=member_ids, item_id__in=item_ids, type_id="COMPLETED"
            )
            .exclude(pk__in=withdrawn)
            .order_by("date", "pk")
        )
        for event in completions:
            previous.setdefault((event.member_id, event.item_id), event.date)

        events = []
        for member_id in member_ids:
            for item_id in item_ids:
                event = Event(
                    member=found[member_id],
                    item_id=item_id,
                    date=date,
                    type_id="COMPLETED",
                )
                stamp(event, person)
                events.append(event)
        Event.objects.bulk_create(events)
        return {
            (member_id, item_id): (
                f"already completed on {previous[(member_id, item_id)]}"
                if (member_id, item_id) in previous
                else None
            )
            for member_id in member_ids
            for item_id in item_ids
        }
