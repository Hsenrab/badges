# Badge Tracker: Requirements

**Updated 29 December 2026**

What the app does in detail is in [How It Works](how-it-works.md).

---

## Why

To track each member's progress through the Girlguiding programme (Unit Meeting Activities, Skills Builders, Interest Badges, themes and awards), plus any other badges the unit gives, without keeping progress by hand in a spreadsheet.

## Who

| Person | Level | Uses it to |
|---|---|---|
| Me and another leader | Owner | Record events, maintain the catalogue, check progress and awards |
| Unit helpers and parents | View only | See progress and what's outstanding for all members |

## The idea in one line

**Store facts, calculate everything else.** The app stores a catalogue of things that can be done or given, and dated events about members. Progress, theme completion, awards and reports are always calculated from those events, never stored.

---

## Scope

### MVP

Built as two epics (DEC-100).

**First: see and print every girl's progress report**

- Catalogue: themes, UMAs, Skills Builders and their parts, Interest Badges and their parts, and the Gold Award Challenge (HOW-02 to HOW-06, HOW-12)
- Catalogue browsing (HOW-26) and guides (HOW-29)
- Import of the catalogue, members and completions from my spreadsheet, repeatable, with duplicates ignored automatically and a choice to add only or also update catalogue items (HOW-16, HOW-19, HOW-22, HOW-25)
- Members, identified by a stable ID only (HOW-01)
- Calculated progress, theme completion and award eligibility (HOW-09 to HOW-13)
- A progress report per member, including what's outstanding, and a list of every member (HOW-14)
- The one-page **parent report**, laid out like my paper version, printed for one member or all of them (HOW-23, HOW-24)

**Second: record at meetings**

- Recording completions and withdrawals, including one activity for several members at once (HOW-07, HOW-08, HOW-20)
- Recording at a meeting (HOW-27) and the withdrawn list (HOW-28)
- Badges presented and Badges owed (HOW-18)
- Adding members and marking them as left (HOW-21)

### Next

- Unit-wide reports (HOW-15); progress as it stood on a past date (HOW-14)
- Badges outside the programme (HOW-17); the design already allows them (HOW-06)
- Bronze, Silver and Gold awards presented (#128)
- Stock list (#129)
- Search and filter events (#135)
- AI help planning meetings from the catalogue

### Not now

Meetings, attendance, a meeting calendar, payments and trips.

---

## Quality expectations

- Works well on a phone, in the browser; recording a completion takes a few taps.
- **New kinds of item and new kinds of event can be added without changing the database design** (HOW-06, HOW-07). Examples: badges outside the programme, "badge given out".
- Programme changes (new themes, activities, badges, parts, awards, the minutes requirement) are data changes, not database changes.
- Every calculated figure can be traced back to the events behind it.
