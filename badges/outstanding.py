from dataclasses import dataclass

from shared.actions import action

from .models import Item, Member
from .progress import BadgeProgress, ThemeProgress, member_progress


@dataclass
class BadgeOutstanding:
    badge: BadgeProgress
    parts: list[Item]
    message: str

    @property
    def needed_remaining(self):
        return self.badge.needed - self.badge.done


@dataclass
class ThemeOutstanding:
    progress: ThemeProgress
    requirements: list[str]
    badges: list[BadgeOutstanding]

    @property
    def count(self):
        return len(self.requirements) + len(self.badges)


@dataclass
class MemberOutstanding:
    member: Member
    themes: list[ThemeOutstanding]
    awards: list
    completed_themes: int
    theme_count: int
    award_summary: str
    wide_award_summary: str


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
    results = []
    for result in progress:
        themes = []
        for theme in result.themes:
            badges = []
            for badge in theme.interest_badges + theme.skills_builders:
                if badge.complete:
                    continue
                remaining = [part.item for part in badge.parts if not part.done]
                message = ", ".join(str(part) for part in remaining)
                needed = badge.needed - badge.done
                if len(remaining) > needed:
                    noun = "part" if needed == 1 else "parts"
                    message = f"{needed} more {noun}, choose from: {message}"
                badges.append(BadgeOutstanding(badge, remaining, message))
            themes.append(ThemeOutstanding(theme, _requirements(theme), badges))
        results.append(
            MemberOutstanding(
                result.member,
                themes,
                result.awards,
                result.completed_themes,
                result.theme_count,
                result.award_summary,
                result.wide_award_summary,
            )
        )
    return results
