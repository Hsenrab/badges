from django import template
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

from badges.guides import guide_for

register = template.Library()


@register.simple_tag(takes_context=True)
def guide_name(context, item, separate=False):
    guide = guide_for(item)
    person = context.get("person")
    visible = (
        guide and person and (person.level == "owner" or item.kind_id in {"IB", "IBP"})
    )
    return mark_safe(
        render_to_string(
            "badges/guide_link.html",
            {
                "item": item,
                "guide_item": item.parent if item.kind_id in {"SBP", "IBP"} else item,
                "guide": guide if visible else None,
                "separate": separate,
            },
        ).strip()
    )
