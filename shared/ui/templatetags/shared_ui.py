from datetime import date

from django import template
from django.conf import settings
from django.contrib.messages import constants
from django.utils import dateformat

register = template.Library()


@register.simple_tag
def message_style(messages):
    highest = max((message.level for message in messages), default=constants.INFO)
    if highest >= constants.ERROR:
        return "error"
    if highest >= constants.WARNING:
        return "warning"
    return "success"


@register.filter
def is_date(value):
    return isinstance(value, date)


@register.filter(expects_localtime=True)
def display_date(value):
    if isinstance(value, date):
        return dateformat.format(value, settings.DATE_FORMAT)
    return value
