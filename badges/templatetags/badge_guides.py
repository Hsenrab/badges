from django import template
from django.template import Context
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
    key = "badges.guide_link"
    if key not in context.render_context:
        context.render_context[key] = context.template.engine.get_template(
            "badges/guide_link.html"
        )
    return mark_safe(
        context.render_context[key]
        .render(
            Context(
                {
                    "item": item,
                    "guide_item": item.parent
                    if item.kind_id in {"SBP", "IBP"}
                    else item,
                    "guide": guide if visible else None,
                    "separate": separate,
                },
                autoescape=context.autoescape,
            )
        )
        .strip()
    )
