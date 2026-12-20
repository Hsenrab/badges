from django.db import transaction
from django.db.models import Count, F, Max
from django.utils import timezone

from shared.actions import action
from shared.records import stamp

from .models import Event, Member


@action(kind="read", level="view")
def counting_completions(person, member):
    """List a member's counting completions, newest first."""
    return (
        member.counting_completions()
        .select_related("item", "item__parent")
        .order_by("-date", "-pk")
    )


@action(kind="change", level="owner")
def withdraw_completion(person, member_id, event_id):
    """Withdraw a completion that still counts."""
    with transaction.atomic():
        member = Member.objects.select_for_update().get(pk=member_id)
        completion = member.counting_completions().get(pk=event_id)
        event = Event(
            member=member,
            item=completion.item,
            type_id="WITHDRAWN",
            date=timezone.localdate(),
            withdraws=completion,
        )
        stamp(event, person)
        event.save()


@action(kind="read", level="view")
def list_members(person):
    """List current members and their counted completions."""
    withdrawn = Event.objects.filter(
        type_id="WITHDRAWN",
        withdraws__type_id="COMPLETED",
        withdraws__member_id=F("member_id"),
        withdraws__item_id=F("item_id"),
    ).values("withdraws_id")
    totals = {
        row["member_id"]: (row["completion_count"], row["latest_completion_date"])
        for row in (
            Event.objects.filter(member__left=False, type_id="COMPLETED")
            .exclude(pk__in=withdrawn)
            .values("member_id")
            .annotate(
                completion_count=Count("pk"),
                latest_completion_date=Max("date"),
            )
        )
    }
    members = Member.objects.filter(left=False).order_by("id")
    for member in members:
        (
            member.completion_count,
            member.latest_completion_date,
        ) = totals.get(member.pk, (0, None))
    return members
