from urllib.parse import urlsplit

from django.shortcuts import get_object_or_404

from shared.actions import action

from .catalogue_import import normalize_guide_url
from .models import Item


def guide_for(item):
    """Return a validated guide URL and whether it is a Drive document."""
    guide_item = item.parent if item.kind_id in {"SBP", "IBP"} else item
    if not guide_item or guide_item.kind_id not in {"UMA", "SB", "IB"}:
        return None
    try:
        url = normalize_guide_url(guide_item.guide_url)
    except ValueError:
        return None
    if not url:
        return None
    return url, urlsplit(url).hostname == "drive.google.com"


@action(kind="read", level="view")
def get_guide(person, item_id):
    """Find an item's guide for any signed-in person."""
    item = get_object_or_404(
        Item.objects.select_related("parent", "theme", "parent__theme"), pk=item_id
    )
    guide = guide_for(item)
    if not guide:
        return None
    return item, *guide
