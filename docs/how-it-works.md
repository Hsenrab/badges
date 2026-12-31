# Badge Tracker: How It Works

**Updated 29 December 2026**

Describes what the app does. Each entry has an ID and title; numbers are never reused.

---

## Words used

| Word | Means |
|---|---|
| **Catalogue** | Everything a member can do or be given: themes, UMAs, Skills Builders, Interest Badges, their parts, other badges, awards |
| **Item** | One entry in the catalogue |
| **Kind** | What sort of item it is, e.g. UMA, Interest Badge part, Gold Award Challenge, other badge |
| **UMA** | Unit Meeting Activity: one activity, in one theme, worth a number of minutes |
| **Part** | One requirement within a Skills Builder or Interest Badge |
| **Event** | A dated fact about a member and an item, e.g. "completed" |
| **Derived** | Calculated from events, never stored |
| **Achieved** | Enough parts completed (HOW-10) |
| **Presented** | A leader has handed the badge over |
| **Owed** | Achieved but not presented |

---

## Members

### HOW-01 Member IDs

A member is known only by an ID made of their initials, an underscore and an 8-character code, e.g. `AV_21EE83B6`. The ID never changes and is the only way the app refers to a member.

### HOW-21 Members joining and leaving

An Owner adds a member by entering 1 to 3 letters for her initials on the members list; they're saved in capitals, and anything else is refused. The app adds a unique random 8-character code to make her ID. A new member appears in the members list and on Record. An Owner can **remove** a member from her progress page after confirming; if she changed since confirmation or has no recorded version, the app warns and does not remove her. She is hidden from the members list, Record and Print all, but her progress page still opens by its URL and says she is removed. All her events are kept.

---

## Catalogue

### HOW-02 Themes

There are six themes, each with a two-letter code:

| Code | Theme |
|---|---|
| KM | Know Myself |
| HA | Have Adventures |
| BW | Be Well |
| EM | Express Myself |
| SF | Skills For My Future |
| TA | Take Action |

### HOW-03 Unit Meeting Activities

Each UMA belongs to one theme and has a minutes value. IDs look like `UMA_<THEME>_<ACTIVITY>`, e.g. `UMA_BW_KHO_KHO`.

### HOW-04 Skills Builders and their parts

Each Skills Builder stage is its own item, belongs to one theme, and has a stage number, e.g. `SB_KM_REFLECT_4`. A name and stage together are unique. Each stage has numbered parts in order, e.g. `SBP_KM_REFLECT_4_01` "Explain how feedback helps you improve".

### HOW-05 Interest Badges and their parts

Each Interest Badge belongs to one theme, e.g. `IB_HA_BACKWOODS_COOKING`, and has numbered parts in order, e.g. `IBP_HA_BACKWOODS_COOKING_01` "Light and maintain a campfire".

### HOW-06 Everything in the catalogue is data

Every item has an ID, a name and a **kind**, and may have a theme, a parent item, a minutes value, a **stage** (Skills Builders), the **number of parts needed** to complete it (HOW-10) and a sort order. Parts without a name are shown as "Part 1", "Part 2"… The list of kinds is itself data, so a new kind of item (e.g. a badge outside the programme) is added without changing the database design. The UMA minutes requirement and the award thresholds are data too.

### HOW-26 Browsing the catalogue

Everyone can browse the catalogue from the menu. Jump links lead to folded, coloured theme cards in imported order and to the Awards card at the end. Each theme shows its counts of UMAs, Skills Builders and Interest Badges and names its imported theme award. Opening a theme shows a table of UMA names and minutes, and folded Skills Builders and Interest Badges with their part counts; opening a badge shows its parts in order. Skills Builders also show their stage. The Awards card lists the imported section awards, with the Gold Award Challenge as Gold's part. Owners can open the catalogue import from the menu; only the import can change the catalogue (HOW-16).

### HOW-29 Guides

UMAs, Skills Builder stages and Interest Badges can have a guide link imported with the catalogue. When a guide exists, its item and parts link to it: Owners see links for all three kinds, and View only sees Interest Badge links. Catalogue badge names and the controls for opening their parts are separate. Record keeps activity names in selection controls as plain text, with a separate Guide link. Printed reports show plain text.

Google Drive guides open on a page in badges with Drive's viewer and a link to open the file in Drive. Girlguiding PDF links open directly in a new tab. Anyone who can use badges can open the guide page.

### HOW-17 Badges outside the programme *(next)*

The catalogue can hold badges that aren't part of the programme, e.g. a special event badge, with or without parts and with no theme. They're recorded like any other item, and don't count towards themes or awards.

---

## Events

### HOW-07 Recording an event

An event says that something happened between a member and a catalogue item on a date:

| Field | Example |
|---|---|
| Event | `REC_000002` |
| Member | `AV_21EE83B6` |
| Type | `COMPLETED` |
| Item | `SBP_KM_REFLECT_4_03` |
| Date | 2026-04-10 |
| Withdraws | Only on a withdrawn event: the event it cancels, e.g. `REC_000001` |

Today the event types are **completed**, **withdrawn** and **presented**. The list of event types is data, so new ones are added without changing the database design. Events are the only source of truth; nothing about a member's progress is stored.

### HOW-08 Events never change

An event is never edited or deleted, and all history is kept. A mistake is put right by recording a **withdrawn** event that points at the original completion or Presented event for the same member and item; the original then no longer counts.

### HOW-20 Recording for several members

Activities done by several members at once are recorded in one go: choose the items and date, then tick the members. The app saves one event per item and member, all together or not at all. It refuses unknown items and members who have left. If a member already has a counting completion for an item, the new event is still saved and the result names the member and activity and says when they previously completed it.

### HOW-27 Recording at a meeting

Owners open **Record** from the menu, filter UMAs and parts by theme, type, maximum time and name, and update their chosen activities before saving. **Apply filters** shows the matching count, total and active filters; **Clear** resets the filters without removing chosen activities. Types can be combined; choosing none shows all types. A time limit shows only activities with a time, including parts where a time is recorded. Chosen activities remain selected when the filter changes and can be removed; **Change** opens the picker with its filters intact. The date starts at today; current members are listed by ID, with the chosen activities they have already completed. After saving the ticked members, a message above the title shows the number recorded and any earlier completion dates, ready for another meeting.

### HOW-18 Badges presented

A Skills Builder stage or Interest Badge is **achieved** when enough of its parts are completed (HOW-10). It is **presented** when a leader hands it to the member; an achieved badge without a counting Presented event is **owed**.

Owners can open **Badges owed** from the menu to see owed badges for current members, grouped by badge in catalogue order with the number owed and member IDs. They can select individual member and badge pairs or select all, choose a date (today by default), and confirm **Mark as presented**. The app checks that the selection is still current and saves one Presented event per pair, all together or not at all. A message shows how many were marked presented. View-only users cannot open the page.

---

## Progress

### HOW-09 UMA minutes

A member's UMA minutes in a theme are the total minutes of the different UMAs they've completed in that theme. Each UMA counts **once** per member, however often it's done.

### HOW-10 Completing a Skills Builder or Interest Badge

A Skills Builder stage or an Interest Badge is complete when the member has completed **enough of its parts**:

| Item | Parts | Needed |
|---|---|---|
| Skills Builder stage | 5 | **any 4** |
| Interest Badge | 3 | **all 3** |

How many parts are needed is data on the item (HOW-06), so it can change without changing the app. Any stage of a Skills Builder counts towards a theme. Progress is shown as parts done out of parts needed, e.g. `3/4`.

### HOW-11 Completing a theme

A member completes a theme when, within that theme, they have:

- completed at least one Skills Builder stage, **and**
- completed at least one Interest Badge, **and**
- reached **240 UMA minutes** (the same for every theme; data, HOW-06).

The achieved date is the date of the counting completion that first meets all three requirements. Withdrawn completions do not count.

### HOW-12 Awards

| Award | Needs |
|---|---|
| Bronze | Any **2** completed themes |
| Silver | Any **4** completed themes |
| Gold | All **6** completed themes **and** the Gold Award Challenge |

Theme awards and section awards are catalogue items that can be named by Presented events; achievement is calculated, not recorded as a completion. The **Gold Award Challenge** is a catalogue item (its own kind, no theme), a part of Gold that a member completes like any other item. The original challenge remains available before the awards file is imported. Thresholds are data (HOW-06). Awards are calculated whenever they're needed; they're never stored. *(Corrected 8 Dec to match the programme: was 1 / 3 / 6.)*

Bronze and Silver are achieved on the date the theme meeting their threshold is completed. Gold is achieved on the later of the date the theme threshold is met and the counting Gold Award Challenge completion date. Dates are recalculated from counting completions, excluding withdrawals.

### HOW-13 What's outstanding

For each theme, the app calculates either "Theme Completed!" or, in order, "finish my Interest Badge" (if one is started and none is complete) or "earn an Interest Badge"; "finish my Skills Builder" or "earn a Skills Builder"; and "N more minutes of UMAs". Completed badge requirements and reached minutes are left out.

For every started, incomplete badge, it names the parts left in catalogue order, using "Part N" for unnamed parts. When fewer parts are needed than remain, it says, for example, "1 more part, choose from: X, Y"; otherwise all remaining parts are listed. These calculations are shared by the member page and parent report.

For each award, it shows how many more themes are needed (and, for Gold, whether the Gold Award Challenge is still to do).

---

## Reports

### HOW-14 A member's progress

A list shows every current member in a card with each theme's Interest Badge, Skills Builder and UMA progress and the date of their latest counted completion (for example 08 Dec 26). Members marked as left are hidden (HOW-21). Each member links to a progress page showing their theme and award progress and what's outstanding (HOW-09 to HOW-13); that page also links to the built parent report (HOW-24). After adding a member, the confirmation links to her progress page. Counting completions show their date in the same format and activity, newest first; the latest 10 are shown initially, with a link to show all. An Owner selects Withdraw… to choose one or more counting completions and Presented events, with the date first and badges labelled `Presented: <badge>`, including the stage for Skills Builders, and confirms them together. If any selection no longer counts, none are withdrawn. Withdrawn completions disappear from the list and progress is recalculated; withdrawing a Presented event makes an achieved badge owed again and returns it to Badges owed. Event history is kept. Done returns to the normal list. View only can see the list but cannot withdraw. Showing progress as it stood on a past date is *(Next)*.

The progress page begins with a short summary of themes completed, a colour strip showing the closest badge progress and UMA minutes for each theme, and the next award to reach. Each theme has a tooltip describing its counts, and a footnote explains the strip. On wider screens, the strip also names each theme and shows its counts. The parent report's progress grid follows the summary, then the member's completions.

On the progress page, choosing an Interest Badge or Skills Builder segment shows the part name and its earliest counting completion date, or "Not done yet" for an unfinished part. The count shows how many parts are needed, even when there are more parts to choose from. A plain "Show dates" link reveals each completed badge's muted date line directly below its row: "Completed 14 Apr 26" or, when it has a counting Presented event, "Completed 14 Apr 26 · Presented 8 Dec 26". The link becomes "Hide dates" while dates are shown. "Show dates" and "Parent report" share one line. Owners and View only can see these dates.

Completed themes show "✓ Completed" in the heading row. When dates are shown, their muted line reads "Theme Award: Achieved 22 Sep 26"; a Presented date is added when available from Awards 3 (#143). The Awards card always names completed awards (for example, "Bronze ✓ Completed") and shows a progress bar only for the next award. Completed awards show a muted "Completed 15 Sep 26" line when dates are on, with a Presented date added when available from Awards 3 (#143). The Gold Award Challenge shows "Done" or "Not done yet"; its counting date appears when dates are on. Date visibility is kept in the progress page URL and works without JavaScript. These details are visible to Owners and View only on the progress page, not the parent report.

### HOW-28 Withdrawn completions

Owners can open a read-only list of withdrawn completions and Presented events from Record. Each block shows the withdrawal date, activity, member, the original event labelled “Completed” or “Presented” with its date, and who withdrew it, newest withdrawal first; dates use the format 08 Dec 26 and parts include their badge name. View only has no access to the list.

### HOW-23 Printing reports

Leaders can open a parent's report from a member's progress page or the members list, or print all current members' reports from the list. Print all shows members in ID order and leaves out members marked as left. Reports print in A4 portrait, each starting on a new page, with no menu, header or buttons. Theme cards print two across, in colour, without splitting a card; the “How do I complete this theme?” details are shown open. The programme picture and available QR codes print with their captions as plain text, without their addresses. Each sample report fits one page; a longer real report continues on another page without splitting a card. Print all uses a fixed number of database queries, regardless of the number of members.

### HOW-24 The parent report

A member's report is available at `/members/<id>/report/` to Owners and View only. Each theme card shows every started badge and its individual parts in catalogue order, UMA minutes, and what remains to complete the theme. Theme colours are stored on the themes.

A one-page report for parents, with:

| Section | Shows |
|---|---|
| **Title** | "Programme Record", the member ID and the month printed, e.g. `Programme Record AV_21EE83B6 Dec-26` |
| **Theme cards** | The six themes in programme order, each showing its status, every started Interest Badge and Skills Builder with a segment for each part, and UMA minutes with a bar towards 240 (can go over, e.g. 255). Incomplete themes include a folded list of what's left (HOW-13), expanded when printed |
| **Our programme** | Girlguiding's programme graphic, with two QR codes whose captions, "Find out more" and "Resources for Interest Badges", link to their addresses without displaying them |
| **What next?** | A short explanation of Interest Badges, Skills Builders and UMAs |
| **Awards** | Bronze, Silver and Gold: "Award completed!" or "You need to complete N more Themes for your … Award"; Gold also says if the Gold Award Challenge is still to do (HOW-12) |

- The content is the **same on every report**. The programme picture is `badges/static/programme.png`; the Find out more link and its QR picture, `badges/static/find-out-more-qr.png`, both go to Girlguiding's programme overview. "What next?" has the real wording in `badges/templates/badges/what_next.html`.
- The Interest Badge resources QR picture and its short HTTPS address live in the database, not the repository. An Owner uploads `interest-badges-qr.png` or `interest-badges-qr.svg` (up to 256 KB), together with `interest-badges-url.txt` containing its address, using **Update** and confirms the preview. Keep real files in `private/`. When none has been imported, the report asks parents to request the link from their leader.
- Badges outside the programme (HOW-17, *next*) won't be on the parent report.

### HOW-15 Unit reports *(next)*

Unit-wide reports show theme completion, UMA, Skills Builder and Interest Badge progress, award eligibility, outstanding requirements and completions over time.

---

## Import

### HOW-16 Importing from the spreadsheet

The catalogue and completions can be imported from a spreadsheet, as often as needed. The import shows a preview first (what's new, what's skipped as a duplicate, and any rows it can't use), then saves everything or nothing. In the MVP, catalogue items are added and changed only through the import. Members named in the completions that the app doesn't know yet are added.

Owners open Import from the menu. They choose Add or Update, upload one or more catalogue, member or completion files and preview the changes before saving or cancelling. Update also imports the optional Interest Badge resources picture and address together (HOW-24); new members and completions are added either way. Files the app doesn't recognise are listed as not used.

The preview title shows Add or Update, with separate sections for new catalogue items, members and completions. After saving, the message counts new and changed catalogue rows, members and completions separately. A new upload replaces the pending preview; an older preview cannot save or cancel the newer upload and returns to the upload page.

### HOW-22 Add or update

Each import starts with a choice:

| Choice | New rows | Catalogue items that already exist |
|---|---|---|
| **Add** | Added | Left as they are; differences shown in the preview |
| **Update** | Added | Updated to match the spreadsheet; each change shown in the preview |

Members, completions and withdrawals are only ever added, whichever is chosen: events never change (HOW-08).

### HOW-25 The spreadsheet files

The import reads the CSV files my spreadsheet exports, one per kind of thing. IDs are unique across all files, so a completion only needs the item's ID.

| File | Columns | Becomes |
|---|---|---|
| `Export_Themes.csv` | `theme_id`, `theme_name` | Themes (e.g. `KM` Know Myself), in display order |
| `Export_UMA_Catalog.csv` | `uma_id`, `name`, `theme_id`, `minutes`, optional `guide_url` | UMAs (`UMA_…`) |
| `Export_Skills_Builders.csv` | `skill_builder_id`, `name`, `theme_id`, `stage`, optional `guide_url` | Skills Builders, one per stage (`SB_…_3`) |
| `Export_SkillsBuilder_Parts.csv` | `activity_id`, `parent_id`, `name`, `minutes` | Skills Builder parts (`SBP_…_01`), 5 per stage; sort order from the ID |
| `Export_Interest_Badges.csv` | `interest_badge_id`, `name`, `theme_id`, optional `guide_url` | Interest Badges (`IB_…`) |
| `Export_InterestBadge_Parts.csv` | `activity_id`, `parent_id`, `name` (blank) | Interest Badge parts (`IBP_…_01`), 3 per badge |
| `Export_Awards.csv` | `award_id`, `name`, `theme_id`, `parent_id` | Theme awards (`TA_…`), section awards (`AW_…`), and the Gold Award Challenge (`GAC`) |
| `Export_Members.csv` | `member_id` | Members |
| `Export_Completions.csv` | `member_id`, `activity_id`, `completion_date` (YYYY-MM-DD), optional `presented_date` (YYYY-MM-DD) | Completion and Presented events |

- Files can be imported together or one at a time; catalogue files are read before completions.
- Theme awards need a known theme; section awards and `GAC` have no theme. Only `GAC` has a parent, `AW_GOLD`, which must be in the catalogue or import. Use Update to attach the existing challenge to Gold. Unknown award IDs are unusable rows.
- `guide_url` accepts HTTPS Google Drive file links or public PDF links on `www.girlguiding.org.uk` and `assets.foleon.com`. Drive resource keys in sharing links are kept. A blank removes the guide on Update; omitting the column leaves existing guides unchanged. Real guide links stay in `private/`, not the sample files or the repository.
- A completion naming a member the app doesn't know adds that member (HOW-16); one naming an unknown item is shown in the preview as a row it can't use.
- A row for an Interest Badge (`IB_…`) or Skills Builder stage (`SB_…_N`) records its Presented date; its `completion_date` is ignored and may be blank. Achieved dates come from part completions. A badge row without a Presented date, or a part or UMA row with one, is shown as a row the import can't use.
- Theme and section awards cannot be imported as completions; their achievement is calculated.
- The preview lists Presented events separately and warns "not achieved yet" when the badge isn't achieved in the app. It can still be saved; both Add and Update add events. The saved message counts presented badges separately.
- Minutes on Skills Builder parts are kept for information only; **only UMA minutes count towards the 240** (HOW-09).
- **The catalogue is still growing:** not every UMA, Skills Builder or Interest Badge is in it yet. More are added over time with the **Add** or **Update** import (HOW-22); until then some themes can't be completed, and that's expected.
- **Sample data in the repo:** the catalogue files are real (the programme itself). **Members and completions are dummy data** covering the cases the reports must handle (`sample-data/README.md`). My real member and completion exports are never committed; they're imported into the app only.
- Part completions without a known date carry the **export date**. That's fine for current progress; progress on a past date (HOW-14, *next*) is only accurate for rows with real dates.

### HOW-19 Duplicates are ignored

Uploading the same spreadsheet again, or a newer one that repeats earlier rows, adds only what's new:

- **A completion** is a duplicate if the member already has a completion of that item, whatever the date. It's skipped.
- **A completion that was withdrawn** is skipped if it has the **same date** as the withdrawn one, so a corrected mistake doesn't come back with the next upload. With a different date it counts as a genuine new completion and is added.
- **A Presented event** is skipped if there is already a counting Presented event for that member and badge, whatever its date, or if a withdrawn Presented event has the same date.
- **A catalogue item** whose ID already exists depends on the choice made when importing (HOW-22): with **Add**, it's skipped and the preview shows any difference (e.g. a new name); with **Update**, its details are updated to match the spreadsheet.

The preview shows how many rows were skipped as duplicates; nothing else is needed from me.

---

## Look

### HOW-30 Heading font

Headings use locally hosted Poppins, including on printed reports. Body text and characters outside the font's Latin subset use the device font.
