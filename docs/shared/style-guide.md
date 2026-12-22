# Shared style guide

Use these rules for every app; use [page patterns](../patterns.md) for markup.
Record an app's own choices in [its design notes](../design.md).

## Look

- Use warm neutrals, one accent colour per app and content in cards on the warm background — pages feel calm and consistent.
- Use the device font for body text; an app may choose a heading font — text stays familiar and readable.
- Use spacing and corners from `shared/static/shared/tokens.css` — the same rhythm carries across pages.
- Borrow GOV.UK behaviour and accessibility, never its look — these apps have their own identity.

## Pages

- On a phone, use one side margin (`--gutter`, about 16 px) shared by the header and the page, and no box inside a box — every pixel of width matters at 390 px, and matching left edges make the page look finished.
- Put the most-used control first and have one main action per screen — common work stays easy to find.
- Keep filters in one compact bar, on one line on a laptop; follow them with “Showing N of M”, the filters in use and Clear — results and their scope stay obvious.
- Fold lists longer than about 10 items, scroll them in a card, or offer “Show all (N)” — long lists do not dominate the page.
- Don't join several details into one sentence with semicolons. Put each on its own line, or put closely related details on one line separated by ' · ' (more fit on one line on a wide screen) — details are quicker to read and scan.
- Use 44 px tap rows with normal-size tick boxes and radio buttons — controls are easy to hit without looking oversized.
- Stack choice groups; options in a row wrap. Use rows for short names and lists for long names, more than about six options, or options to compare (such as members or activities) — choices stay easy to scan.
- Where space is tight, use short labels such as UMA, SB and IB with the full name for screen readers — labels fit without losing meaning.
- Use at most one danger-coloured red action per screen — destructive actions stand out.
- Line headings up with the text under them — content is easier to scan.

## Checking

- Include screenshots at 390 px and 1280 px in every visual pull request — both phone and laptop layouts can be reviewed.
