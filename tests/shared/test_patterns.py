import re
from datetime import UTC, date, datetime

import pytest
from django import forms
from django.conf import settings
from django.contrib import messages
from django.template import Context, Template
from django.template.loader import render_to_string
from django.utils import timezone as django_timezone

pytestmark = pytest.mark.area_pages


@pytest.mark.django_db
def test_patterns_gallery_requires_person_and_is_linked_from_home(client):
    assert client.get("/dev/patterns/").url == "/dev/people/"
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    assert b'href="/dev/patterns/"' in client.get("/").content
    content = client.get("/dev/patterns/").content.decode()
    simple = content.split('<section class="patterns-section" id="simple-confirm">', 1)[
        1
    ].split("</section>", 1)[0]
    assert "<h3>Publish this note?</h3>" in simple
    assert "<h3>Remove AV_21EE83B6?</h3>" in simple
    assert ">Publish note</button>" in simple
    assert ">Remove member</button>" in simple
    assert simple.count(">Cancel</button>") == 2
    assert simple.count("button--danger") == 1
    assert "<table" not in simple
    font_examples = content.split(
        '<section class="patterns-section" id="heading-fonts">', 1
    )[1].split('<section class="patterns-section">', 1)[0]
    for key, name in (
        ("device", "Device font"),
        ("atkinson", "Atkinson Hyperlegible"),
        ("lato", "Lato"),
        ("nunito", "Nunito"),
        ("source", "Source Sans 3"),
    ):
        assert f"font-example--{key}" in font_examples
        assert f"<h3>{name}</h3>" in font_examples
    assert font_examples.count('class="site-name"') == 5
    assert font_examples.count("<h3>Page title</h3>") == 5
    assert font_examples.count("<h3>Card title</h3>") == 5
    assert 'aria-describedby="id_email_error"' in content
    assert 'id="id_email_error"' in content
    assert content.count('class="cards"') == 4
    assert content.count('class="cards-container"') == 4
    assert re.findall(r'style="--bar-colour: ([^"]+)"', content) == [
        "#a74236",
        "#317153",
        "#73529a",
    ]
    assert "5 / 4" in content
    assert "15 / 20" in content
    assert "445 / 240 min" in content
    assert "<h3>Segment labels</h3>" in content
    assert 'aria-label="Artist: 2 of 3 done"' in content
    assert 'aria-label="Artist, no part prefix: 2 of 3 done"' in content
    assert "<strong>Part 1 · Drawing from life</strong>" in content
    assert "<strong>Drawing from life</strong>" in content
    assert len(re.findall(r"<script\b", content, re.IGNORECASE)) == 1
    assert '<script src="/static/shared/htmx-2.0.8.min.js" defer></script>' in content
    assert content.count('class="bars"') == 4
    examples = content.split("<h3>Examples</h3>", 1)[1].split("</article>", 1)[0]
    assert 'class="bars"' in examples
    assert "--card-colour" not in examples
    assert "--bar-colour" not in examples
    card_gallery = content.split("<h2>Cards</h2>", 1)[1].split(
        '<section class="patterns-section patterns-progress-examples">'
    )[0]
    assert card_gallery.count('class="card"') == 12
    form_choices = content.split("<h2>Form choices</h2>", 1)[1].split("</section>", 1)[
        0
    ]
    assert form_choices.count('type="checkbox"') == 10
    assert form_choices.count('type="radio"') == 2
    assert "<legend>Choose a time</legend>" in content
    assert content.count('class="choice-group"') == 3
    for legend, variant, name in (
        ("Activities in a row", "choice-options", "activity-row"),
        (
            "Activities in a list",
            "choice-options choice-options--list",
            "activity-list",
        ),
    ):
        group = content.split(f"<legend>{legend}</legend>", 1)[1].split(
            "</fieldset>", 1
        )[0]
        assert f'<div class="{variant}">' in group
        options = group.split("</div>", 1)[0]
        assert re.findall(rf'name="{name}" value="(\w+)"', options) == [
            "walk",
            "read",
            "sing",
            "cook",
            "draw",
        ]
    assert content.count("--card-colour:") == 8
    assert content.count('<summary class="card__heading">') == 2
    narrow = content.split(
        '<section class="patterns-section patterns-narrow-example">'
    )[1]
    boxes = re.findall(
        r'<div class="cards-container"><div class="cards">(.*?)</div></div>',
        narrow,
        re.DOTALL,
    )
    assert [box.count('class="card"') for box in boxes] == [2, 2, 2]
    for heading in (
        "Terracotta",
        "Green",
        "Plum",
        "Ochre",
        "App accent",
        "Folded card",
    ):
        assert heading in narrow


@pytest.mark.django_db
def test_pick_list_filters_and_preserves_choices(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    response = client.get(
        "/dev/patterns/",
        {"q": "Choice 02", "theme": "Creative", "chosen": ["1", "2"]},
        HTTP_HX_REQUEST="true",
    )
    content = response.content.decode()
    assert "<!doctype html>" not in content
    assert "Showing 1 of 30" in content
    assert "Choice 02" in content and "Creative" in content
    assert 'type="hidden" name="chosen" value="1"' in content
    assert 'name="chosen" value="2" checked' in content
    response = client.get(
        "/dev/patterns/",
        {"q": "no match", "chosen": ["1", "2"]},
        HTTP_HX_REQUEST="true",
    )
    assert b"Nothing matches: no match" in response.content
    assert response.content.count(b'type="hidden" name="chosen"') == 2
    response = client.get("/dev/patterns/", {"chosen": ["1", "2"]})
    assert b"<!doctype html>" in response.content
    assert b'name="chosen" value="1" checked' in response.content
    assert b'name="chosen" value="2" checked' in response.content


@pytest.mark.django_db
def test_pick_list_chips_and_history_restore(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    response = client.get(
        "/dev/patterns/",
        {"favourite": "1", "available": "1", "new": "1", "picker": "folded-picker"},
        HTTP_HX_REQUEST="true",
    )
    assert b'id="folded-picker-results"' in response.content
    assert b"Showing 5 of 30" in response.content
    assert b"Favourites, Available, New" in response.content
    assert b'id="folded-picker-chosen" hx-swap-oob="true"' in response.content
    response = client.get(
        "/dev/patterns/",
        HTTP_HX_REQUEST="true",
        HTTP_HX_HISTORY_RESTORE_REQUEST="true",
    )
    assert b"<!doctype html>" in response.content
    assert (
        b'<noscript><button type="submit">Apply</button></noscript>' in response.content
    )
    assert (
        b'hx-sync="this:replace" hx-disabled-elt="find .tick-list"' in response.content
    )


@pytest.mark.django_db
def test_pick_list_form_and_clear(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    content = client.get("/dev/patterns/").content.decode()
    assert re.findall(r'<script[^>]+src="([^"]+)"', content) == [
        "/static/shared/htmx-2.0.8.min.js"
    ]
    assert sorted(
        p.name for p in (settings.BASE_DIR / "shared/static/shared").glob("*.js")
    ) == ["htmx-2.0.8.min.js"]
    forms = re.findall(r'<form[^>]*class="pick-list".*?</form>', content, re.DOTALL)
    assert len(forms) == 2
    for picker, form in zip(("picker", "folded-picker"), forms, strict=True):
        assert 'hx-get="/dev/patterns/"' in form
        assert f'hx-target="#{picker}-results"' in form
        assert "delay:300ms" in form and "submit," in form
        assert 'hx-replace-url="true"' in form and "hx-push-url" not in form
        assert form.index('<button type="submit" hidden>') < form.index('name="clear"')
        inputs = re.findall(r'<input[^>]*name="chosen"[^>]*>', form)
        assert len(inputs) == 30
        assert all("hx-get" not in item and "hx-trigger" not in item for item in inputs)
        assert re.findall(r'id="([^"]+)"', "".join(inputs)) == [
            f"{picker}-choice-{number}" for number in range(1, 31)
        ]
    response = client.get(
        "/dev/patterns/",
        {
            "q": "02",
            "theme": "Creative",
            "chosen": ["1", "2"],
            "clear": "1",
            "picker": "picker",
        },
        HTTP_HX_REQUEST="true",
    )
    assert b"<!doctype html>" not in response.content
    assert b"Showing 30 of 30" in response.content
    assert b'name="chosen" value="1" checked' in response.content
    assert b'name="chosen" value="2" checked' in response.content
    assert (
        b'id="picker-filters" class="filter-bar" hx-swap-oob="true"' in response.content
    )
    assert response["HX-Replace-Url"] == "/dev/patterns/?chosen=1&chosen=2"
    response = client.get(
        "/dev/patterns/",
        {"q": "02", "theme": "Creative", "chosen": ["2"], "clear": "1"},
    )
    assert b"Showing 30 of 30" in response.content
    assert b'name="chosen" value="2" checked' in response.content
    assert b'name="chosen" value="1" checked' not in response.content
    assert b'hx-swap-oob="true"' not in response.content


def test_tick_list_and_tag_rendering():
    content = render_to_string(
        "shared/patterns/tick_list.html",
        {
            "legend": "Activities",
            "hint": "Select all that apply",
            "name": "activity",
            "choices": [{"value": "a", "label": "Walk", "note": "Already completed"}],
        },
    )
    assert "<legend>Activities</legend>" in content
    assert "Select all that apply" in content and "Already completed" in content
    assert " checked" not in content
    tag = render_to_string(
        "shared/patterns/tag.html", {"text": "Nature", "tag_colour": "#317153"}
    )
    assert 'style="--tag-colour: #317153"' in tag
    assert ">Nature</span>" in tag


@pytest.mark.parametrize(("development", "azure"), [(False, False), (True, True)])
def test_patterns_gallery_is_development_only(client, settings, development, azure):
    settings.DEVELOPMENT = development
    settings.AZURE = azure
    assert client.get("/dev/patterns/").status_code == 404


@pytest.mark.parametrize(
    ("context", "description", "segments", "filled", "extra", "percent"),
    [
        ({"done": 0, "needed": 7}, "0 of 7 done", 7, 0, "", "0%"),
        ({"done": 7, "needed": 7}, "7 of 7 done", 7, 7, "", "100%"),
        ({"done": 5, "needed": 7}, "5 of 7 done", 7, 5, "", "71%"),
        ({"done": 5, "needed": 4}, "5 of 4 done", 4, 4, "+1", "125%"),
        ({"done": 15, "needed": 20}, "15 of 20 done", 0, 0, "", "75%"),
        (
            {"done": 445, "needed": 240, "unit": "min"},
            "445 of 240 min done",
            0,
            0,
            "+",
            "185%",
        ),
        ({"flags": [True, False, True]}, "2 of 3 done: parts 1 and 3", 3, 2, "", "67%"),
    ],
)
def test_progress_bar_examples(context, description, segments, filled, extra, percent):
    content = render_to_string("shared/patterns/bar.html", context)
    assert f'aria-label="{description}' in content
    assert (
        len(re.findall(r'class="bar__segment(?: bar__segment--done)?"', content))
        == segments
    )
    assert content.count("bar__segment--done") == filled
    assert percent in content
    if extra:
        assert f'class="bar__extra">{extra}</span>' in content
    if segments == 0:
        assert '<progress class="bar__smooth"' in content
        assert f'value="{min(context["done"], context["needed"])}"' in content
    if "flags" in context:
        assert re.findall(r'class="bar__segment( bar__segment--done)?"', content) == [
            " bar__segment--done",
            "",
            " bar__segment--done",
        ]


@pytest.mark.parametrize(
    ("flags", "done", "parts", "percent", "extra"),
    [
        ([True, True, False, True, False], 3, "1, 2 and 4", "75%", ""),
        ([True] * 5, 5, "1, 2, 3, 4 and 5", "125%", "+1"),
    ],
)
def test_progress_flags_with_needed(flags, done, parts, percent, extra):
    context = {"flags": flags, "needed": 4}
    content = render_to_string("shared/patterns/bar.html", context)
    assert f'role="img" aria-label="{done} of 4 done: parts {parts}"' in content
    assert f"{done} / 4" in content
    assert content.count('class="bar__segment') == 6
    assert content.count("bar__segment--done") == done
    assert f'class="bar__extra">{extra}</span>' in content
    assert percent in content
    assert f'value="{min(done, 4)}" max="4"' in content

    content = render_to_string(
        "shared/patterns/bar.html",
        {**context, "label": "Parts", "labels": [{"title": "First"}] * 5},
    )
    assert f'role="group" aria-label="Parts: {done} of 4 done"' in content
    assert content.count("popovertarget=") == 5
    assert 'aria-label="Part 1, done: First"' in content
    assert f'class="bar__extra" aria-hidden="true">{extra}</span>' in content


def test_progress_flags_needed_keeps_part_based_smooth_threshold():
    content = render_to_string(
        "shared/patterns/bar.html", {"flags": [True, False], "needed": 13}
    )
    assert 'aria-label="1 of 13 done: parts 1"' in content
    assert content.count('class="bar__segment') == 3
    assert 'value="1" max="13"' in content
    content = render_to_string(
        "shared/patterns/bar.html", {"flags": [True] * 13, "needed": 4}
    )
    assert 'aria-label="13 of 4 done"' in content
    assert 'class="bar__segments"' not in content
    assert 'value="4" max="4"' in content
    assert "325%" in content
    assert 'class="bar__extra">+9</span>' in content


def test_progress_flags_with_zero_needed():
    content = render_to_string(
        "shared/patterns/bar.html", {"flags": [True, False], "needed": 0}
    )
    assert 'aria-label="1 of 0 done: parts 1"' in content
    assert "1 / 0" in content
    assert 'value="0" max="1"' in content
    assert "0%" in content
    assert 'class="bar__extra">+1</span>' in content


@pytest.mark.django_db
def test_progress_gallery_shows_flagged_targets(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    content = client.get("/dev/patterns/").content.decode()
    assert 'role="group" aria-label="Four needed: 3 of 4 done"' in content
    assert 'role="group" aria-label="Four needed, all done: 5 of 4 done"' in content
    assert "3 / 4" in content
    assert "5 / 4" in content


@pytest.mark.parametrize("size", ["auto", "full", "compact", "mini"])
def test_progress_bar_size_and_optional_percent(size):
    content = render_to_string(
        "shared/patterns/bar.html",
        {
            "done": 5,
            "needed": 7,
            "size": size,
            "show_percent": False,
            "label": "Skills",
        },
    )
    assert f'bar--{size}"' in content
    assert "Skills" in content
    assert "5 / 7" in content
    assert "bar__percent" not in content


def test_progress_bar_custom_colour_is_local_to_bar():
    content = render_to_string(
        "shared/patterns/bar.html",
        {"done": 5, "needed": 7, "bar_colour": "#317153"},
    )
    assert 'style="--bar-colour: #317153"' in content


def test_progress_bar_renders_independently():
    content = render_to_string("shared/patterns/bar.html", {"done": 5, "needed": 7})
    assert 'class="bar-container"' in content
    assert 'class="bars"' not in content
    assert 'class="bar__smooth bar__smooth--fallback"' in content


def test_progress_segment_labels_have_unique_targets_and_accessible_names():
    context = {
        "flags": [True, False, True],
        "label": "Artist",
        "labels": [
            {"title": "Drawing from life", "detail": "Done 03 Dec 26"},
            {"title": "Printing"},
        ],
    }
    first = render_to_string("shared/patterns/bar.html", context)
    second = render_to_string("shared/patterns/bar.html", context)
    for content in (first, second):
        assert 'role="group" aria-label="Artist: 2 of 3 done"' in content
        assert 'aria-label="Part 1, done: Drawing from life, Done 03 Dec 26"' in content
        assert 'aria-label="Part 2, not done: Printing"' in content
        targets = re.findall(r'popovertarget="([^"]+)"', content)
        ids = re.findall(r'class="bar__label-pop" id="([^"]+)" popover', content)
        assert len(targets) == 2
        assert targets == ids
        assert len(set(ids)) == 2
        assert '<span class="bar__segment bar__segment--done"></span>' in content
        assert "<script" not in content.lower()
    assert set(re.findall(r'popovertarget="([^"]+)"', first)).isdisjoint(
        re.findall(r'popovertarget="([^"]+)"', second)
    )


@pytest.mark.parametrize("show_part_prefix", [None, True, False])
def test_progress_segment_part_prefix(show_part_prefix):
    context = {
        "flags": [True, False, False],
        "needed": 2,
        "labels": [
            {"title": "Part 1", "detail": "Finished"},
            {"title": "Printing"},
            {"title": "<Painting>", "detail": "Not yet"},
        ],
    }
    if show_part_prefix is not None:
        context["show_part_prefix"] = show_part_prefix
    content = render_to_string("shared/patterns/bar.html", context)
    if show_part_prefix is False:
        assert "<strong>Part 1</strong>" in content
        assert "<strong>Printing</strong>" in content
        assert 'aria-label="Done, 1 of 3: Part 1, Finished"' in content
        assert 'aria-label="Not done, 2 of 3: Printing"' in content
        assert 'aria-label="Not done, 3 of 3: &lt;Painting&gt;, Not yet"' in content
    else:
        assert "<strong>Part 1 · Part 1</strong>" in content
        assert "<strong>Part 2 · Printing</strong>" in content
        assert 'aria-label="Part 1, done: Part 1, Finished"' in content
        assert 'aria-label="Part 2, not done: Printing"' in content


def test_compact_bar_escapes_labels_and_skips_empty_entries():
    content = render_to_string(
        "shared/patterns/bar.html",
        {
            "done": 1,
            "needed": 3,
            "size": "compact",
            "labels": [None, {"title": "<Printing>"}, {"title": ""}],
        },
    )
    assert 'role="group" aria-label="1 of 3 done"' in content
    assert 'aria-label="Part 2, not done: &lt;Printing&gt;"' in content
    assert content.count("popovertarget=") == 1
    assert content.count('<span class="bar__segment') == 2
    assert "<Printing>" not in content


@pytest.mark.parametrize(
    "context",
    [
        {"done": 1, "needed": 3},
        {"done": 1, "needed": 3, "size": "mini", "labels": [{"title": "One"}]},
        {"done": 1, "needed": 13, "labels": [{"title": "One"}]},
        {"done": 1, "needed": 3, "unit": "min", "labels": [{"title": "One"}]},
    ],
)
def test_progress_bar_without_segment_labels_stays_an_image(context):
    content = render_to_string("shared/patterns/bar.html", context)
    assert 'role="img"' in content
    assert "popovertarget" not in content
    assert "bar__label-pop" not in content


def test_progress_styles_use_accent_and_content_sized_columns():
    styles = (settings.BASE_DIR / "shared/static/shared/patterns.css").read_text()
    tokens = (settings.BASE_DIR / "shared/static/shared/tokens.css").read_text()
    assert "var(--bar-colour, var(--card-colour, var(--accent)))" in styles
    assert "grid-template-columns: max-content minmax(0, var(--bar-max))" in styles
    assert not re.search(r"\b\d+ch\b", styles)
    assert "@property --accent" in tokens


def test_heading_fonts_are_local_and_swap_with_device_fallback():
    static = settings.BASE_DIR / "shared/static/shared"
    fonts = (static / "fonts.css").read_text()
    tokens = (static / "tokens.css").read_text()
    base = (static / "base.css").read_text()
    patterns = (static / "patterns.css").read_text()
    assert "--font-heading: var(--font);" in tokens
    assert "font-family: var(--font);" in base
    assert "font-family: var(--font-heading);" in base
    assert "font-family: var(--font-heading);" in patterns
    assert fonts.count("font-display: swap;") == 16
    assert "https:" not in fonts and "http:" not in fonts
    for name in ("atkinson-hyperlegible", "lato", "nunito", "source-sans-3"):
        assert (static / "fonts" / name / "OFL.txt").is_file()
        for weight in (400, 700):
            for subset in ("latin", "latin-ext"):
                path = f"fonts/{name}/{subset}-{weight}.woff2"
                assert path in fonts
                assert (static / path).read_bytes().startswith(b"wOF2")


@pytest.mark.parametrize(
    ("status", "text"),
    [
        ("complete", "Complete"),
        ("in_progress", "In progress"),
        ("not_started", "Not started"),
    ],
)
def test_status_label(status, text):
    assert f">{text}</span>" in render_to_string(
        "shared/patterns/status.html", {"status": status}
    )


@pytest.mark.django_db
def test_messages_share_one_box_before_title(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    request = client.get("/example/").wsgi_request
    messages.success(request, "Saved one")
    messages.warning(request, "Check two")
    messages.error(request, "Fix three")
    content = render_to_string("example/import.html", request=request)
    assert content.count('class="message-box ') == 1
    assert content.index("Saved one") < content.index("<h1>")
    assert "Check two" in content and "Fix three" in content
    assert 'message-box--error" role="alert"' in content


@pytest.mark.django_db
def test_success_message_is_polite_and_only_shown_once(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    client.post("/example/", {"text": "Test"})
    content = client.get("/example/").content.decode()
    assert content.count("Note saved.") == 1
    assert 'message-box--success" role="status"' in content
    assert content.index("Note saved.") < content.index("<h1>")
    assert "Note saved." not in client.get("/example/").content.decode()


def test_error_summary_links_to_each_field():
    class ExampleForm(forms.Form):
        first = forms.CharField()
        second = forms.CharField()

    form = ExampleForm({})
    content = render_to_string("shared/patterns/error_summary.html", {"form": form})
    assert "There is a problem" in content
    assert 'href="#id_first"' in content
    assert 'href="#id_second"' in content


def test_dates_and_confirmation_values():
    template = Template(
        "{% load shared_ui %}{{ first|display_date }}|{{ second|display_date }}"
    )
    assert (
        template.render(
            Context({"first": date(2026, 12, 8), "second": date(2025, 5, 12)})
        )
        == "08 Dec 26|12 May 25"
    )
    content = render_to_string(
        "shared/patterns/value.html", {"value": date(2026, 9, 8)}
    )
    assert '<time datetime="2026-09-08">08 Sep 26</time>' in content


def test_datetime_uses_local_date_for_confirmation():
    value = datetime(2026, 12, 8, 0, 30, tzinfo=UTC)
    with django_timezone.override("America/New_York"):
        content = render_to_string("shared/patterns/value.html", {"value": value})
        assert '<time datetime="2026-12-07">07 Dec 26</time>' in content
        template = Template(
            "{% load shared_ui tz %}{% localtime off %}"
            "{{ value|display_date }}{% endlocaltime %}"
        )
        assert template.render(Context({"value": value})) == "08 Dec 26"
