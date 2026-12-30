from django.db.models import Prefetch

from shared.actions import action

from .models import Item, Theme


@action(kind="read", level="view")
def list_catalogue(person):
    """List the programme catalogue by theme."""

    def ordered_parts(kind):
        return Prefetch(
            "item_set",
            queryset=Item.objects.filter(kind_id=kind)
            .select_related("parent")
            .order_by("sort_order", "id"),
            to_attr="parts",
        )

    themes = list(
        Theme.objects.order_by("sort_order", "code").prefetch_related(
            Prefetch(
                "item_set",
                queryset=Item.objects.filter(kind_id="UMA").order_by("name", "id"),
                to_attr="umas",
            ),
            Prefetch(
                "item_set",
                queryset=Item.objects.filter(kind_id="TA").order_by("name", "id"),
                to_attr="theme_awards",
            ),
            Prefetch(
                "item_set",
                queryset=Item.objects.filter(kind_id="SB")
                .order_by("stage", "name", "id")
                .prefetch_related(ordered_parts("SBP")),
                to_attr="skills_builders",
            ),
            Prefetch(
                "item_set",
                queryset=Item.objects.filter(kind_id="IB")
                .order_by("name", "id")
                .prefetch_related(ordered_parts("IBP")),
                to_attr="interest_badges",
            ),
        )
    )
    for theme in themes:
        theme.uma_count = len(theme.umas)
        theme.skills_builder_count = len(theme.skills_builders)
        theme.interest_badge_count = len(theme.interest_badges)
        for item in theme.skills_builders + theme.interest_badges:
            item.part_count = len(item.parts)
    awards = list(Item.objects.filter(kind_id__in=("AW", "GAC")).order_by("id"))
    return {
        "themes": themes,
        "awards": sorted(
            (item for item in awards if item.kind_id == "AW"),
            key=lambda item: (
                {"AW_BRONZE": 0, "AW_SILVER": 1, "AW_GOLD": 2}.get(item.pk, 3),
                item.name,
            ),
        ),
        "gold_award_challenge": next(
            (item for item in awards if item.pk == "GAC"), None
        ),
        "has_gold_award": any(item.pk == "AW_GOLD" for item in awards),
    }
