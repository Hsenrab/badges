from datetime import date

from django import forms
from django.conf import settings
from django.contrib.messages import constants
from django.contrib.messages.storage.base import Message
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from shared.access.views import require_person


@require_GET
def patterns(request):
    if not settings.DEVELOPMENT or settings.AZURE:
        raise Http404
    return require_person(show_patterns)(request)


def pick_list_context(request):
    clear_filters = request.GET.get("clear") == "1"
    filters = {
        name: "" if clear_filters else request.GET.get(name, "")
        for name in ("q", "theme", "kind")
    }
    chosen = set(request.GET.getlist("chosen"))
    all_choices = [
        {
            "value": str(number),
            "label": f"Choice {number:02}",
            "theme": "Nature" if number % 2 else "Creative",
            "kind": "Indoor" if number % 3 else "Outdoor",
            "favourite": number % 2 == 0,
            "available": number % 3 != 0,
            "new": number > 15,
            "checked": str(number) in chosen,
        }
        for number in range(1, 31)
    ]
    chips = [
        {
            "name": name,
            "label": label,
            "checked": not clear_filters and request.GET.get(name) == "1",
        }
        for name, label in (
            ("favourite", "Favourites"),
            ("available", "Available"),
            ("new", "New"),
        )
    ]
    choices = [
        choice
        for choice in all_choices
        if filters["q"].casefold() in choice["label"].casefold()
        and (not filters["theme"] or filters["theme"] == choice["theme"])
        and (not filters["kind"] or filters["kind"] == choice["kind"])
        and all(not chip["checked"] or choice[chip["name"]] for chip in chips)
    ]
    selects = []
    for name, label, options in (
        ("theme", "Theme", ("Nature", "Creative")),
        ("kind", "Place", ("Indoor", "Outdoor")),
    ):
        selects.append(
            {
                "name": name,
                "label": label,
                "options": [
                    {
                        "value": value,
                        "label": value or "All",
                        "selected": filters[name] == value,
                    }
                    for value in ("", *options)
                ],
            }
        )
    picker_id = (
        "folded-picker" if request.GET.get("picker") == "folded-picker" else "picker"
    )
    url = reverse("patterns")
    return {
        "picker_id": picker_id,
        "filter_url": url,
        "clear_filters": clear_filters,
        "filters": filters,
        "selects": selects,
        "chips": chips,
        "choices": choices,
        "hidden_choices": [
            choice
            for choice in all_choices
            if choice["checked"] and choice not in choices
        ],
        "chosen_labels": [
            choice["label"] for choice in all_choices if choice["checked"]
        ],
        "total": len(all_choices),
        "choice_legend": "Choose activities",
        "active_filters": [
            value
            for value in (filters["q"], filters["theme"], filters["kind"])
            if value
        ]
        + [chip["label"] for chip in chips if chip["checked"]],
    }


def show_patterns(request):
    picker = pick_list_context(request)
    if request.headers.get("HX-Request") == "true" and not request.headers.get(
        "HX-History-Restore-Request"
    ):
        picker["update_chosen"] = picker["picker_id"] == "folded-picker"
        picker["clear_oob"] = picker["clear_filters"]
        response = render(request, "shared/patterns/pick_results.html", picker)
        if picker["clear_filters"]:
            params = request.GET.copy()
            for name in (
                "clear",
                "q",
                "theme",
                "kind",
                "favourite",
                "available",
                "new",
                "picker",
            ):
                params.pop(name, None)
            response["HX-Replace-Url"] = f"{picker['filter_url']}?{params.urlencode()}"
        return response

    examples = [
        {"label": "Not started", "done": 0, "needed": 7},
        {"label": "Complete", "done": 7, "needed": 7},
        {"label": "Over target", "done": 5, "needed": 4},
        {"label": "Many parts", "done": 15, "needed": 20},
        {"label": "Minutes", "done": 445, "needed": 240, "unit": "min"},
        {"label": "Parts 1 and 3", "flags": [True, False, True]},
    ]

    class ExampleForm(forms.Form):
        name = forms.CharField(label="Name")
        email = forms.EmailField(label="Email")

    form = ExampleForm({"name": "", "email": "not-an-email"})
    form.is_valid()
    return render(
        request,
        "shared/patterns.html",
        {
            **picker,
            "progress_examples": examples,
            "segment_examples": [
                {
                    "label": "Artist",
                    "flags": [True, False, True],
                    "labels": [
                        {"title": "Drawing from life", "detail": "Done 03 Dec 26"},
                        {"title": "Printing", "detail": "Not done yet"},
                        {"title": "Painting", "detail": "Done 08 Dec 26"},
                    ],
                },
                {
                    "label": "Safety",
                    "flags": [True, True, False, False],
                    "labels": [
                        {"title": "Fire safety", "detail": "Done 03 Dec 26"},
                        {"title": "First aid", "detail": "Done 08 Dec 26"},
                        {"title": "Road safety", "detail": "Not done yet"},
                        {"title": "Water safety", "detail": "Not done yet"},
                    ],
                },
                {
                    "label": "Four needed",
                    "needed": 4,
                    "flags": [True, True, False, True, False],
                    "labels": [
                        {"title": "Part one"},
                        {"title": "Part two"},
                        {"title": "Part three"},
                        {"title": "Part four"},
                        {"title": "Part five"},
                    ],
                },
                {
                    "label": "Four needed, all done",
                    "needed": 4,
                    "flags": [True, True, True, True, True],
                    "labels": [
                        {"title": "Part one"},
                        {"title": "Part two"},
                        {"title": "Part three"},
                        {"title": "Part four"},
                        {"title": "Part five"},
                    ],
                },
            ],
            "heading_fonts": [
                ("device", "Device font"),
                ("atkinson", "Atkinson Hyperlegible"),
                ("lato", "Lato"),
                ("nunito", "Nunito"),
                ("source", "Source Sans 3"),
            ],
            "example_form": form,
            "example_messages": [
                Message(constants.SUCCESS, "Your changes were saved."),
                Message(constants.WARNING, "Check the remaining details."),
                Message(constants.ERROR, "Something needs your attention."),
            ],
            "example_date": date(2026, 12, 8),
            "tick_choices": [
                {
                    "value": number,
                    "label": f"Activity {number}",
                    "note": "Already completed" if number in (3, 7) else "",
                }
                for number in range(1, 11)
            ],
        },
    )
