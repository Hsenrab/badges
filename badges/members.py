import secrets

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max
from django.utils import timezone

from shared.actions import action
from shared.import_export import Proposal
from shared.records import stamp

from .models import Event, Member


class StaleConfirmation(Exception):
    pass


@action(kind="propose", level="owner")
def propose_member_left(person, inputs):
    member = Member.objects.filter(pk=inputs["member"]).first()
    if (
        member is None
        or member.left
        or member.changed_at is None
        or member.changed_at.isoformat() != inputs["version"]
    ):
        raise StaleConfirmation
    return Proposal(title=f"Remove {member.pk}?")


@action(kind="change", level="owner")
def add_member(person, initials):
    """Add a member using their initials."""
    if (
        not isinstance(initials, str)
        or not 1 <= len(initials) <= 3
        or not initials.isascii()
        or not initials.isalpha()
    ):
        raise ValueError("Initials must be 1 to 3 letters.")

    initials = initials.upper()
    while True:
        member_id = f"{initials}_{secrets.token_hex(4).upper()}"
        try:
            with transaction.atomic():
                member = Member(id=None)
                stamp(member, person)
                member.id = member_id
                member.save(force_insert=True)
            return member
        except IntegrityError:
            if not Member.objects.filter(pk=member_id).exists():
                raise


@action(kind="change", level="owner")
def mark_member_left(person, member_id, expected_changed_at=None):
    """Mark a member as left without changing their events."""
    with transaction.atomic():
        member = Member.objects.select_for_update().filter(pk=member_id).first()
        if expected_changed_at is not None and (
            member is None
            or member.left
            or member.changed_at is None
            or member.changed_at.isoformat() != expected_changed_at
        ):
            raise StaleConfirmation
        if member is None:
            raise Member.DoesNotExist
        if not member.left:
            member.left = True
            stamp(member, person)
            member.save()


@action(kind="read", level="view")
def counting_completions(person, member):
    """List a member's counting completions, newest first."""
    return (
        member.counting_completions()
        .select_related("item", "item__parent")
        .order_by("-date", "-pk")
    )


@action(kind="change", level="owner")
def withdraw_events(person, member_id, event_ids):
    """Withdraw selected completions and Presented events that still count."""
    with transaction.atomic():
        member = Member.objects.select_for_update().get(pk=member_id)
        events = list(
            counting_withdrawable_events(person, member).filter(pk__in=event_ids)
        )
        if not event_ids or len(events) != len(event_ids):
            raise Event.DoesNotExist
        for target in events:
            event = Event(
                member=member,
                item_id=target.item_id,
                type_id="WITHDRAWN",
                date=timezone.localdate(),
                withdraws=target,
            )
            stamp(event, person)
            event.save()


@action(kind="read", level="view")
def counting_withdrawable_events(person, member):
    """List a member's counting completions and presentations, newest first."""
    withdrawn = Event.objects.filter(
        member=member,
        type_id="WITHDRAWN",
        withdraws__type_id__in=("COMPLETED", "PRESENTED"),
        withdraws__member_id=F("member_id"),
        withdraws__item_id=F("item_id"),
    ).values("withdraws_id")
    return (
        Event.objects.filter(member=member, type_id__in=("COMPLETED", "PRESENTED"))
        .exclude(pk__in=withdrawn)
        .select_related("item", "item__parent")
        .order_by("-date", "-pk")
    )


@action(kind="read", level="owner")
def list_withdrawals(person):
    """List withdrawn events, newest withdrawal first."""
    return (
        Event.objects.filter(
            type_id="WITHDRAWN",
            withdraws__type_id__in=("COMPLETED", "PRESENTED"),
            withdraws__member_id=F("member_id"),
            withdraws__item_id=F("item_id"),
        )
        .select_related("member", "item", "item__parent", "withdraws", "changed_by")
        .order_by("-date", "-pk")
    )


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
