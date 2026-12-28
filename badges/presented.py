import json
from dataclasses import dataclass
from datetime import date

from django.db import transaction
from django.db.models import F

from shared.actions import action
from shared.import_export import Proposal, Row
from shared.records import stamp

from .members import StaleConfirmation
from .models import Event, Member
from .progress import member_progress


@dataclass
class OwedBadge:
    badge: object
    members: list


def _owed(person, members):
    members = list(members)
    history = {member.pk: [] for member in members}
    for pk, member_id in (
        Event.objects.filter(member_id__in=history)
        .order_by("pk")
        .values_list("pk", "member_id")
    ):
        history[member_id].append(pk)
    withdrawn = Event.objects.filter(
        type_id="WITHDRAWN",
        withdraws__type_id="PRESENTED",
        withdraws__member_id=F("member_id"),
        withdraws__item_id=F("item_id"),
    ).values("withdraws_id")
    presented = set(
        Event.objects.filter(member_id__in=history, type_id="PRESENTED")
        .exclude(pk__in=withdrawn)
        .values_list("member_id", "item_id")
    )

    grouped = {}
    for result in member_progress(person, members):
        achieved = []
        state = []
        for theme in result.themes:
            for badge in theme.skills_builders + theme.interest_badges:
                state.append(
                    (
                        badge.item.pk,
                        badge.item.name,
                        badge.item.stage,
                        theme.theme.pk,
                        badge.done,
                        badge.needed,
                        [(part.item.pk, part.done) for part in badge.parts],
                    )
                )
                if badge.complete:
                    achieved.append(badge.item)
        member = result.member
        member.presentation_snapshot = json.dumps(
            [
                member.pk,
                member.changed_at.isoformat() if member.changed_at else None,
                history[member.pk],
                state,
            ],
            separators=(",", ":"),
        )
        for badge in achieved:
            if (member.pk, badge.pk) not in presented:
                grouped.setdefault(badge.pk, OwedBadge(badge, [])).members.append(
                    member
                )

    def catalogue_order(group):
        badge = group.badge
        theme = badge.theme
        return (
            theme.sort_order,
            theme.pk,
            0 if badge.kind_id == "SB" else 1,
            badge.stage is None if badge.kind_id == "SB" else False,
            badge.stage or 0 if badge.kind_id == "SB" else 0,
            badge.name,
            badge.pk,
        )

    return sorted(grouped.values(), key=catalogue_order)


@action(kind="read", level="owner")
def owed_badges(person):
    """List achieved, unpresented badges for current members."""
    return _owed(person, Member.objects.filter(left=False).order_by("pk"))


def _inputs(inputs):
    try:
        pairs = inputs["pairs"]
        date_text = inputs["date"]
        if not isinstance(pairs, list) or not pairs or not isinstance(date_text, str):
            raise ValueError
        presented_date = date.fromisoformat(date_text)
        if presented_date.isoformat() != date_text:
            raise ValueError
        selected = {}
        for pair in pairs:
            member, badge, snapshot = pair["member"], pair["badge"], pair["snapshot"]
            if not all(
                isinstance(value, str) and value for value in (member, badge, snapshot)
            ):
                raise ValueError
            key = (member, badge)
            if key in selected:
                raise ValueError
            selected[key] = snapshot
    except (KeyError, TypeError, ValueError):
        raise ValueError("Choose badges and members and enter a valid date.") from None
    return selected, presented_date


def _check(person, selected, members):
    available = {}
    for group in _owed(person, members):
        for member in group.members:
            available[(member.pk, group.badge.pk)] = (member, group.badge)
    for key, snapshot in selected.items():
        if key not in available or available[key][0].presentation_snapshot != snapshot:
            raise StaleConfirmation
    return available


@action(kind="propose", level="owner")
def propose_presented(person, inputs):
    """Confirm the selected badges and presentation date."""
    selected, presented_date = _inputs(inputs)
    members = Member.objects.filter(
        pk__in={member for member, _ in selected}, left=False
    ).order_by("pk")
    available = _check(person, selected, members)
    return Proposal(
        title="Mark badges as presented?",
        new=[
            Row(
                label=f"{available[key][1]} — {key[0]}",
                detail=presented_date.isoformat(),
            )
            for key in selected
        ],
    )


@action(kind="change", level="owner")
def mark_presented(person, inputs):
    """Record all selected presentations if their confirmation is still current."""
    selected, presented_date = _inputs(inputs)
    with transaction.atomic():
        members = list(
            Member.objects.select_for_update()
            .filter(pk__in={member for member, _ in selected}, left=False)
            .order_by("pk")
        )
        available = _check(person, selected, members)
        events = []
        for key in selected:
            member, badge = available[key]
            event = Event(
                member=member, item=badge, type_id="PRESENTED", date=presented_date
            )
            stamp(event, person)
            events.append(event)
        return Event.objects.bulk_create(events)
