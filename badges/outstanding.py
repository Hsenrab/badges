from collections import defaultdict
from dataclasses import dataclass

from django.db.models import F

from shared.actions import action

from .models import Event, Item, Member
from .progress import BadgeProgress, ThemeProgress, member_progress


@dataclass
class BadgeOutstanding:
    badge: BadgeProgress
    parts: list[Item]
    message: str


@dataclass
class ThemeOutstanding:
    progress: ThemeProgress
    requirements: list[str]
    badges: list[BadgeOutstanding]


@dataclass
class MemberOutstanding:
    member: Member
    themes: list[ThemeOutstanding]
    awards: list


def _requirements(theme):
    if theme.complete:
        return ["Theme Completed!"]
    requirements = []
    for badges, finish, earn in (
        (
            theme.interest_badges,
            "finish my Interest Badge",
            "earn an Interest Badge",
        ),
        (theme.skills_builders, "finish my Skills Builder", "earn a Skills Builder"),
    ):
        if not any(badge.complete for badge in badges):
            requirements.append(finish if badges else earn)
    if theme.uma_minutes < theme.uma_needed:
        requirements.append(
            f"{theme.uma_needed - theme.uma_minutes} more minutes of UMAs"
        )
    return requirements


@action(kind="read", level="view")
def member_outstanding(person, members):
    """Describe outstanding theme requirements and badge parts for the given members."""
    progress = member_progress(person, members)
    badge_ids = {
        badge.item.pk
        for result in progress
        for theme in result.themes
        for badge in theme.interest_badges + theme.skills_builders
        if not badge.complete
    }
    parts = defaultdict(list)
    for part in Item.objects.filter(parent_id__in=badge_ids).order_by(
        "sort_order", "id"
    ):
        parts[part.parent_id].append(part)

    withdrawn = Event.objects.filter(
        type_id="WITHDRAWN",
        withdraws__type_id="COMPLETED",
        withdraws__member_id=F("member_id"),
        withdraws__item_id=F("item_id"),
    ).values("withdraws_id")
    completed = set(
        Event.objects.filter(
            member_id__in=[result.member.pk for result in progress],
            type_id="COMPLETED",
            item__parent_id__in=badge_ids,
        )
        .exclude(pk__in=withdrawn)
        .values_list("member_id", "item_id")
    )
    results = []
    for result in progress:
        themes = []
        for theme in result.themes:
            badges = []
            for badge in theme.interest_badges + theme.skills_builders:
                if badge.complete:
                    continue
                remaining = [
                    part
                    for part in parts[badge.item.pk]
                    if (result.member.pk, part.pk) not in completed
                    and part.kind_id == f"{badge.item.kind_id}P"
                ]
                message = ", ".join(str(part) for part in remaining)
                needed = badge.needed - badge.done
                if len(remaining) > needed:
                    noun = "part" if needed == 1 else "parts"
                    message = f"{needed} more {noun}, choose from: {message}"
                badges.append(BadgeOutstanding(badge, remaining, message))
            themes.append(ThemeOutstanding(theme, _requirements(theme), badges))
        results.append(MemberOutstanding(result.member, themes, result.awards))
    return results
