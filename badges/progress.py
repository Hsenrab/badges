from dataclasses import dataclass, field

from django.db.models import F

from shared.actions import action

from .models import Event, Member, Rule, Theme

THEME_ORDER = ("KM", "HA", "BW", "EM", "SF", "TA")


@dataclass
class BadgeProgress:
    item: object
    parts_done: int = 0

    @property
    def complete(self):
        return (
            self.item.parts_needed is not None
            and self.parts_done >= self.item.parts_needed
        )


@dataclass
class ThemeProgress:
    theme: Theme
    uma_minutes: int = 0
    skills_builders: list = field(default_factory=list)
    interest_badges: list = field(default_factory=list)
    complete: bool = False


@dataclass
class MemberProgress:
    member: Member
    themes: list


@action(kind="read", level="view")
def calculate_progress(person):
    """Calculate current progress for every member."""
    members = list(Member.objects.order_by("id"))
    themes = sorted(
        Theme.objects.all(),
        key=lambda theme: (
            THEME_ORDER.index(theme.code)
            if theme.code in THEME_ORDER
            else len(THEME_ORDER),
            theme.sort_order,
            theme.code,
        ),
    )
    minutes_needed = Rule.objects.get(pk="UMA_MINUTES_PER_THEME").value
    progress = {
        member.pk: MemberProgress(
            member, [ThemeProgress(theme=theme) for theme in themes]
        )
        for member in members
    }
    by_theme = {
        member_id: {entry.theme.pk: entry for entry in result.themes}
        for member_id, result in progress.items()
    }
    withdrawn = Event.objects.filter(
        type_id="WITHDRAWN",
        withdraws__type_id="COMPLETED",
        withdraws__member_id=F("member_id"),
        withdraws__item_id=F("item_id"),
    ).values("withdraws_id")
    completions = (
        Event.objects.filter(
            type_id="COMPLETED", item__kind_id__in=("UMA", "SBP", "IBP")
        )
        .exclude(pk__in=withdrawn)
        .select_related("item", "item__parent")
    )
    seen = set()
    badges = {}
    for event in completions:
        key = (event.member_id, event.item_id)
        if key in seen:
            continue
        seen.add(key)
        item = event.item
        if item.kind_id == "UMA":
            theme = by_theme[event.member_id].get(item.theme_id)
            if theme:
                theme.uma_minutes += item.minutes or 0
        else:
            parent = item.parent
            if not parent or parent.kind_id != item.kind_id[:2]:
                continue
            theme = by_theme[event.member_id].get(parent.theme_id)
            if not theme:
                continue
            badge_key = (event.member_id, parent.pk)
            if badge_key not in badges:
                badge = badges[badge_key] = BadgeProgress(parent)
                target = (
                    theme.skills_builders
                    if parent.kind_id == "SB"
                    else theme.interest_badges
                )
                target.append(badge)
            badges[badge_key].parts_done += 1

    for result in progress.values():
        for theme in result.themes:
            theme.skills_builders.sort(
                key=lambda badge: (badge.item.name, badge.item.pk)
            )
            theme.interest_badges.sort(
                key=lambda badge: (badge.item.name, badge.item.pk)
            )
            theme.complete = (
                theme.uma_minutes >= minutes_needed
                and any(badge.complete for badge in theme.skills_builders)
                and any(badge.complete for badge in theme.interest_badges)
            )
    return progress
