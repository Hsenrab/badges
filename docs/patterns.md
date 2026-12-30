# Shared page patterns

Follow the [shared style guide](shared/style-guide.md) for the look and page rules.
See `/dev/patterns/` in development for examples. Use the shared stylesheet;
do not copy the CSS into an app.

## A page's own CSS and scripts

For a page such as yonder's map, use the `head` and `scripts` blocks to load
its own static files:

```django
{% extends "shared/base.html" %}
{% load static %}

{% block head %}
<link rel="stylesheet" href="{% static 'map/map.css' %}">
{% endblock %}

{% block scripts %}
<script type="module" src="{% static 'map/map.js' %}"></script>
{% endblock %}
```

## Content Security Policy

Every page enforces a Content Security Policy. Scripts, stylesheets, images,
fonts, connections and workers default to the app's own origin. Inline style
attributes are allowed for colour variables; inline scripts and `<style>`
elements are not.

Add sources in the app-owned `config/app_settings.py`. For example, yonder's
map needs:

```python
CSP_ADDITIONS = {
    "connect-src": ["https://tiles.openfreemap.org"],
    "worker-src": ["blob:"],
}
```

Additions are also supported for `script-src`, `img-src`, `font-src`,
`style-src`, and `style-src-attr`. They extend rather than replace the starter
policy. Script `'unsafe-inline'` and `'unsafe-eval'` are rejected at startup;
`'unsafe-inline'` is accepted only for `style-src-attr`. HTMX uses the shared
stylesheet for indicators instead of injecting a `<style>` element.

## Heading font

The app's `app.css` sets `--font-heading`, just as it sets `--accent`. To
change it in an existing app such as badges, edit `badges/static/app.css`:

```css
--font-heading: "Nunito", var(--font);
```

Choose `Atkinson Hyperlegible`, `Lato`, `Nunito`, or `Source Sans 3`. Remove
the setting to use the device font. Compare them at `/dev/patterns/`; the
fonts are included locally, and body text always uses the device font.
Characters not included in the bundled Latin fonts fall back to the device.

## Site header and menu

**Use this when:** every page needs navigation and the signed-in person.
Links come from the app's `nav.html`; mark the current link with
`aria-current="page"` using `request.resolver_match.url_name`. The shared
header displays the links in a row or behind a native Menu on narrow screens.

## Page header

**Use this when:** a page needs a title, optional back link and at most one
main action.

```django
{% include "shared/patterns/page_header.html" with title="Notes" back_url=back_url action_url=import_url action_text="Import notes" only %}
```

`back_text` defaults to "Back". Omit `back_url` or `action_url` to hide them.

## Simple confirmation

**Use this when:** confirming one action on one record. For an import of many
rows, use the default `confirm_flow` summary instead.

Store the inputs in the session and call `confirm_flow` as usual, with a
question as the proposal title and a `back` URL for the page the person came
from. Pass the following to show the simple page:

```python
simple = {
    "button_text": "Remove member",
    "lines": ["This removes the member from the group."],
    "danger": True,
}
```

`lines` is optional and should contain at most two short lines. Omit `danger`
for a normal action; use it only for a destructive action and never alongside
another red action on the same screen. Cancel drops the inputs and returns to
`back`; a successful action also returns there with a message.

Keep the access checks in both the proposal and apply actions. As with the
import summary, `confirm_flow` rebuilds the proposal on submission before
applying it in a transaction. Rebuilding alone does **not** prevent a stale
confirmation: a single-record action must also check the version that was
shown. For example, for a `Note` whose every edit calls `stamp`:

```python
class StaleConfirmation(Exception):
    pass


@action(kind="propose", level="owner")
def propose_remove_note(person, inputs):
    note = Note.objects.filter(pk=inputs["id"]).first()
    if note is None or note.changed_at.isoformat() != inputs["version"]:
        raise StaleConfirmation
    return Proposal(f"Remove {note.text}?")


@action(kind="change", level="owner")
def remove_note(person, inputs):
    note = Note.objects.select_for_update().filter(pk=inputs["id"]).first()
    if note is None or note.changed_at.isoformat() != inputs["version"]:
        raise StaleConfirmation
    note.delete()
    return {"removed": 1}
```

Before redirecting to the confirmation page, store the record's ID and
`changed_at.isoformat()` as `id` and `version` in the session inputs. In the
confirm view, pass those same inputs to `remove_note` from the apply callback
and use that record's checked state for the heading and lines. Give each
confirmation its own session key (for example, using a random UUID in the
confirmation URL), so opening another tab cannot replace its inputs.
Catch `StaleConfirmation` around `confirm_flow`, discard the inputs, show a
warning and redirect back. This checks the version before showing the page
and again under a row lock in `confirm_flow`'s apply transaction. Use a
non-null version that changes on **every** relevant edit; include related
state in the version and lock it too when the action depends on it. Do not
replace the expected version with the current one on POST.

## Message box

**Use this when:** reporting the result of an action. Use Django's
`messages.success`, `messages.warning` or `messages.error` in a view; the
base page combines messages in one box before the page title. Errors are
announced immediately, other messages politely.

## Error summary

**Use this when:** a form has validation errors. Include
`shared/patterns/error_summary.html` with `form=form` at the top of the form.
Render each field's errors next to that field as well, and associate them
using `aria-describedby`.

## Empty state

**Use this when:** a list has no items. Include
`shared/patterns/empty.html` with `text`, and optionally `link_url` and
`link_text` to suggest the next step.

## Date

**Use this when:** displaying a date. Load `shared_ui` and use `display_date`
inside `<time datetime="{{ value|date:'Y-m-d' }}">`; the shared `DATE_FORMAT`
produces `08 Dec 26`. The `time` element uses tabular numbers.

## Choice groups

**Use this when:** choosing from related options. Groups stack; use the default
row for short names, or add `choice-options--list` for long names, more than
about six options, or options people need to compare.

```html
<fieldset class="choice-group">
  <legend>Choose activities</legend>
  <div class="choice-options">
    <label><input type="checkbox" name="activity" value="walk"> Walk</label>
    <label><input type="checkbox" name="activity" value="read"> Read</label>
  </div>
</fieldset>
```

**Setting:** add `choice-options--list` to `choice-options` for one option per
line; omit it for a wrapping row. The same markup works with radio buttons.

## Tick list

Include `shared/patterns/tick_list.html` with `legend`, optional `hint`,
`name`, and `choices`. Each choice has `value`, `label`, optional `note` and
`checked`. Pass `single=True` for radio buttons instead of checkboxes.

## Filter bar and pick list

`shared/patterns/pick_list.html` combines the filter bar and results. Supply
`picker_id` (unique on the page), `filter_url`, `filters.q`,
`selects`, `chips`, `choices`, `hidden_choices`, `total`, `choice_legend`,
and `active_filters`. Each select has `name`, `label`, and `options` with
`value`, `label`, and `selected`. Chips have `name`, `label`, `checked`, and
an optional `accessible_name`. Choices use the tick-list fields; pass
`single=True` for one choice. `hidden_choices` contains selected choices not
in the current results, so they are submitted with the next filter change.
Validate submitted choices against the choices the person may access.
For a single-choice picker, use the last submitted `chosen` value: it replaces
any previously selected hidden value.

The form submits `q`, select and chip names, and repeated `chosen` values.
The view filters its choices, builds the context, and returns
`shared/patterns/pick_results.html` when `HX-Request` is `true` (but renders
the full page for an `HX-History-Restore-Request`). Selection changes do not
send requests; the next filter request submits the current choices. Requests
are synchronized per picker, and choices are disabled while a request is in
flight so its response cannot overwrite a newer selection. Otherwise render
the full page. When `clear=1`,
reset the filters but keep the submitted choices; for HTMX, set `clear_oob`
to replace the filter bar and return `HX-Replace-Url` with the cleared URL.
See `shared/ui/views.py` for a working example. HTMX 2.0.8 is served locally and replaces the URL;
without JavaScript the Apply button submits the same form. Put a pick list
inside native `details` to offer a folded "Chosen: … Change" summary. To
update that summary after a filter request, set `update_chosen=True` and
provide a span with the ID
`{{ picker_id }}-chosen` and `hx-swap-oob="true"` in the HTMX response, as
the gallery does. History snapshots are disabled for the picker so Back
reconstructs the controls from the URL rather than restoring stale values.

## Tag

Include `shared/patterns/tag.html` with `text` and optional `tag_colour`.
The tag uses `--tag-colour`, or the app accent if omitted. Keep text readable.

## Card grid

**Use this when:** several related cards should fit the available space.
The grid keeps their markup order and stacks them when space is narrow.

```html
<div class="cards-container">
  <div class="cards">
    <article class="card">First card</article>
    <article class="card">Second card</article>
  </div>
</div>
```

**Setting:** `--card-min` sets the preferred minimum card width on the grid
(default `250px`); cards can shrink below it to fit a narrower container. The
`cards-container` makes the grid's gap and card padding respond to its width,
using `--card-gap`, `--card-gap-narrow`, `--card-padding`, and
`--card-padding-narrow` from `tokens.css`. A page containing a card uses the
warm page background rather than the usual white main box.

## Card

**Use this when:** content needs a distinct, scannable surface. The heading
is optional; choose a heading level that fits the page.

```html
<article class="card" style="--card-colour: #317153">
  <header class="card__heading"><h2>Heading</h2></header>
  <p>Card content.</p>
</article>
```

**Setting:** `--card-colour` sets the edge and heading tint for that card.
Omit it to use the app accent. Text stays the normal dark text; the tint is
deliberately light even when the chosen colour is dark. `--card-tint` controls
the tint strength for all cards (default `18%`).

## Folded card

**Use this when:** supporting content can be disclosed on demand. The native
`details` element opens and closes without JavaScript.

```html
<article class="card" style="--card-colour: #317153">
  <details>
    <summary class="card__heading">Heading</summary>
    <p>Card content.</p>
  </details>
</article>
```

**Setting:** `--card-colour` works exactly as on a card; omit it for the app
accent. Add `open` to `details` if the content should start expanded.

## Progress bar

Include `shared/patterns/bar.html` with either `done` and `needed` counts or
`flags`, an ordered list of booleans. A flag shows exactly which part is done:
Pass `needed` with `flags` to count against a target different from the number of parts.

```django
{% include "shared/patterns/bar.html" with flags=parts_done label="Skills" only %}
{% include "shared/patterns/bar.html" with done=minutes needed=goal unit="min" label="Time" only %}
```

An optional `size` is `auto` (the default), `full`, `compact`, or `mini`.
Full shows the count, bar and percentage, compact omits the percentage, and
mini shows only the count. Auto hides the percentage below 140px of track
space and shows just the count below 60px; these breakpoints are in
`tokens.css`. Segments switch to a smooth bar when they cannot each fit at
least 8px. Pass `show_percent=False` to hide the percentage.
Counts must be non-negative integers. More than 12 parts and all bars with a
`unit` use a smooth bar. The fill uses the enclosing `--card-colour`, or the
accent if there is none; pass `bar_colour` to set `--bar-colour` on one bar.
Bars stop growing at `--bar-max` (default `18rem`). Wrap related bars in
`<div class="bars">` to align their count, track, extra and percentage columns
within that group. A single bar needs no wrapper. Counts and percentages use
tabular numbers, with a thin space around the slash. Screen readers hear the
count and, for segmented bars, which parts are done.

For individual parts, pass `labels`, an ordered list of dictionaries with a
`title` and optional `detail` (format dates as `03 Dec 26`):

```python
part_labels = [
    {"title": "Drawing from life", "detail": "Done 03 Dec 26"},
    {"title": "Printing", "detail": "Not done yet"},
]
```

```django
{% include "shared/patterns/bar.html" with flags=parts_done labels=part_labels label="Artist" only %}
{% include "shared/patterns/bar.html" with flags=parts_done labels=part_labels label="Artist" show_part_prefix=False only %}
```

Tap, click or press Enter or Space on a labelled segment to open its label;
press it again, press Escape or choose elsewhere to close it. Missing labels
leave their segments unchanged. Smooth and mini bars ignore labels; automatic
bars hide them when there is too little space for segments. Labels do not print.
Popup headings start with `Part N · ` by default. Pass `show_part_prefix=False`
to show only the title; screen readers still hear the part's position and status.

## Status label

Include `shared/patterns/status.html` with `status="complete"`,
`status="in_progress"`, or `status="not_started"`. The text is always shown;
the colours use the status tokens in `tokens.css`.
