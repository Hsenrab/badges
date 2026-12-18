from django.db.models import Prefetch

from shared.actions import action

from .models import Item, Theme


@action(kind="read", level="view")
def list_catalogue(person):
    """List the programme catalogue by theme."""

    def ordered_parts(kind):
        return Prefetch(
            "item_set",
            queryset=Item.objects.filter(kind_id=kind).order_by("sort_order", "id"),
            to_attr="parts",
        )

    themes = Theme.objects.order_by("sort_order", "code").prefetch_related(
        Prefetch(
            "item_set",
            queryset=Item.objects.filter(kind_id="UMA").order_by("name", "id"),
            to_attr="umas",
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
    return {
        "themes": themes,
        "gold_award_challenge": Item.objects.filter(kind_id="GAC")
        .order_by("id")
        .first(),
    }
