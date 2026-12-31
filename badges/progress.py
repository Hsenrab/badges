from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction

from django.contrib.humanize.templatetags.humanize import apnumber
from django.db.models import F, Q
from django.utils.dateformat import format as format_date

from shared.actions import action

from .models import Event, Item, Member, Rule, Theme


@dataclass
class PartProgress:
    item: Item
    done: bool


@dataclass
class BadgeProgress:
    item: Item
    done: int
    needed: int
    complete: bool
    achieved_date: date | None = None
    presented_date: date | None = None
    parts: list[PartProgress] = field(default_factory=list)
    flags: list[bool] = field(default_factory=list)
    labels: list[dict] = field(default_factory=list)


@dataclass
class ProgressMeasure:
    done: int
    needed: int
    fill: int

    @property
    def counts(self):
        return f"{self.done}\u2009/\u2009{self.needed}"


@dataclass
class ThemeProgress:
    theme: Theme
    uma_minutes: int
    uma_needed: int
    skills_builders: list = field(default_factory=list)
    interest_badges: list = field(default_factory=list)
    complete: bool = False
    interest_measure: ProgressMeasure = field(
        default_factory=lambda: ProgressMeasure(0, 0, 0)
    )
    skills_measure: ProgressMeasure = field(
        default_factory=lambda: ProgressMeasure(0, 0, 0)
    )
    uma_measure: ProgressMeasure = field(
        default_factory=lambda: ProgressMeasure(0, 0, 0)
    )
    screen_reader_summary: str = ""
    wide_summary: str = ""
    achieved_date: date | None = None

    @property
    def uma_percent(self):
        return (
            min(100, 100 * self.uma_minutes // self.uma_needed)
            if self.uma_needed
            else 0
        )

    @property
    def status(self):
        if self.complete:
            return "✓ Completed"
        if self.uma_minutes or self.interest_badges or self.skills_builders:
            return "In progress"
        return "Not started"

    @property
    def uma_over(self):
        return self.uma_minutes > self.uma_needed


@dataclass
class AwardProgress:
    name: str
    achieved: bool
    themes_needed: int
    challenge_needed: bool
    achieved_date: date | None = None
    challenge_date: date | None = None
    themes_required: int = 0
    is_next: bool = False

    @property
    def themes_needed_words(self):
        return apnumber(self.themes_needed)


@dataclass
class MemberProgress:
    member: Member
    themes: list
    completed_themes: int = 0
    awards: list[AwardProgress] = field(default_factory=list)
    theme_count: int = 0
    award_summary: str = ""
    wide_award_summary: str = ""


def _measure(done, needed):
    fill = min(100, 100 * done // needed) if needed else 0
    return ProgressMeasure(done, needed, fill)


def _badge_measure(badges, default_needed):
    if not badges:
        return _measure(0, default_needed or 0)
    badge = max(
        badges,
        key=lambda progress: (
            Fraction(progress.done, max(progress.needed, 1)),
            progress.done,
        ),
    )
    return _measure(badge.done, badge.needed)


def _badge_summary(label, measure):
    if measure.needed:
        return f"{measure.done} of {measure.needed} {label} parts"
    return f"{label} not started"


def _award_requirement(award):
    requirements = []
    if award.themes_needed:
        noun = "theme" if award.themes_needed == 1 else "themes"
        requirements.append(f"{award.themes_needed} more {noun}")
    if award.challenge_needed:
        requirements.append("Gold Award Challenge")
    return " and ".join(requirements)


def _award_summaries(awards):
    achieved = [f"{award.name} ✓" for award in awards if award.achieved]
    next_award = next((award for award in awards if not award.achieved), None)
    if next_award is None:
        return "All awards completed", " · ".join(achieved)
    requirement = _award_requirement(next_award)
    mobile = f"Next award: {next_award.name} · {requirement}"
    wide = f"Next: {next_award.name} · {requirement}"
    if achieved:
        wide = " · ".join([*achieved, wide])
    return mobile, wide


@action(kind="read", level="view")
def member_progress(person, members):
    """Calculate current progress for the given members."""
    members = list(members)
    themes = list(Theme.objects.order_by("sort_order", "code"))
    rules = dict(
        Rule.objects.filter(
            pk__in=(
                "UMA_MINUTES_PER_THEME",
                "BRONZE_THEMES",
                "SILVER_THEMES",
                "GOLD_THEMES",
            )
        ).values_list("code", "value")
    )
    minutes_needed = rules["UMA_MINUTES_PER_THEME"]
    progress = {
        member.pk: MemberProgress(
            member, [ThemeProgress(theme, 0, minutes_needed) for theme in themes]
        )
        for member in members
    }
    by_theme = {
        member_id: {entry.theme.pk: entry for entry in result.themes}
        for member_id, result in progress.items()
    }
    withdrawn = Event.objects.filter(
        type_id="WITHDRAWN",
        withdraws__type_id__in=("COMPLETED", "PRESENTED"),
        withdraws__member_id=F("member_id"),
        withdraws__item_id=F("item_id"),
    ).values("withdraws_id")
    events = (
        Event.objects.filter(
            (
                Q(type_id="COMPLETED")
                & (Q(item__kind_id__in=("UMA", "SBP", "IBP")) | Q(item_id="GAC"))
            )
            | Q(type_id="PRESENTED", item__kind_id__in=("IB", "SB")),
            member_id__in=progress,
        )
        .exclude(pk__in=withdrawn)
        .select_related("item", "item__parent", "item__parent__kind")
        .order_by("date", "pk")
    )
    seen = {}
    badges = {}
    presented = {}
    for event in events:
        key = (event.member_id, event.item_id)
        if event.type_id == "PRESENTED":
            presented.setdefault(key, event.date)
            continue
        if key in seen:
            continue
        seen[key] = event.date
        item = event.item
        if item.pk == "GAC":
            continue
        elif item.kind_id == "UMA":
            theme = by_theme[event.member_id].get(item.theme_id)
            if theme:
                theme.uma_minutes += item.minutes or 0
        else:
            parent = item.parent
            if not parent or parent.kind_id != item.kind_id[:2]:
                continue
            needed = parent.parts_needed
            if needed is None:
                needed = parent.kind.default_parts_needed
            if needed is None:
                continue
            theme = by_theme[event.member_id].get(parent.theme_id)
            if not theme:
                continue
            badge_key = (event.member_id, parent.pk)
            if badge_key not in badges:
                badge = badges[badge_key] = BadgeProgress(parent, 0, needed, False)
                target = (
                    theme.skills_builders
                    if parent.kind_id == "SB"
                    else theme.interest_badges
                )
                target.append(badge)
            badge = badges[badge_key]
            badge.done += 1
            badge.complete = badge.done >= badge.needed
            if badge.done == badge.needed:
                badge.achieved_date = event.date

        if (
            theme
            and theme.achieved_date is None
            and theme.uma_minutes >= minutes_needed
            and any(badge.complete for badge in theme.skills_builders)
            and any(badge.complete for badge in theme.interest_badges)
        ):
            theme.achieved_date = event.date

    parts = defaultdict(list)
    default_parts_needed = {}
    for part in (
        Item.objects.filter(kind_id__in=("IBP", "SBP"))
        .select_related("parent", "parent__kind")
        .order_by("sort_order", "id")
    ):
        parts[part.parent_id].append(part)
        if part.parent and part.parent.kind.default_parts_needed is not None:
            default_parts_needed.setdefault(
                part.parent.kind_id, part.parent.kind.default_parts_needed
            )
    for (member_id, badge_id), badge in badges.items():
        badge.presented_date = presented.get((member_id, badge_id))
        badge.parts = [
            PartProgress(part, (member_id, part.pk) in seen)
            for part in parts[badge_id]
            if part.kind_id == f"{badge.item.kind_id}P"
        ]
        badge.flags = [part.done for part in badge.parts]
        badge.labels = [
            {
                "title": str(part.item),
                "detail": (
                    f"Done {format_date(seen[(member_id, part.item.pk)], 'd M y')}"
                    if part.done
                    else "Not done yet"
                ),
            }
            for part in badge.parts
        ]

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
            theme.interest_measure = _badge_measure(
                theme.interest_badges, default_parts_needed.get("IB")
            )
            theme.skills_measure = _badge_measure(
                theme.skills_builders, default_parts_needed.get("SB")
            )
            theme.uma_measure = _measure(theme.uma_minutes, theme.uma_needed)
            theme.screen_reader_summary = (
                f"{theme.theme.name}: "
                f"{_badge_summary('Interest Badge', theme.interest_measure)}, "
                f"{_badge_summary('Skills Builder', theme.skills_measure)}, "
                f"{theme.uma_minutes} of {theme.uma_needed} UMA minutes"
            )
            if theme.complete:
                theme.wide_summary = "✓ Completed"
            elif theme.status == "Not started":
                theme.wide_summary = "Not started"
            else:
                theme.wide_summary = (
                    f"{theme.interest_measure.counts} · "
                    f"{theme.skills_measure.counts} · {theme.uma_minutes} min"
                )
        result.completed_themes = sum(theme.complete for theme in result.themes)
        result.theme_count = len(result.themes)
        theme_dates = sorted(
            theme.achieved_date
            for theme in result.themes
            if theme.achieved_date is not None
        )
        for award in ("Bronze", "Silver", "Gold"):
            themes_required = rules[f"{award.upper()}_THEMES"]
            themes_needed = max(0, themes_required - result.completed_themes)
            challenge_date = (
                seen.get((result.member.pk, "GAC")) if award == "Gold" else None
            )
            challenge_needed = award == "Gold" and challenge_date is None
            achieved = themes_needed == 0 and not challenge_needed
            threshold_date = (
                theme_dates[themes_required - 1]
                if themes_required and len(theme_dates) >= themes_required
                else None
            )
            achieved_date = threshold_date
            if achieved and challenge_date is not None:
                achieved_date = (
                    max(threshold_date, challenge_date)
                    if threshold_date
                    else challenge_date
                )
            result.awards.append(
                AwardProgress(
                    name=award,
                    achieved=achieved,
                    themes_needed=themes_needed,
                    challenge_needed=challenge_needed,
                    achieved_date=achieved_date if achieved else None,
                    challenge_date=challenge_date,
                    themes_required=themes_required,
                )
            )
        next_award = next(
            (award for award in result.awards if not award.achieved), None
        )
        if next_award:
            next_award.is_next = True
        result.award_summary, result.wide_award_summary = _award_summaries(
            result.awards
        )
    return [progress[member.pk] for member in members]
