# Decisions

Frozen on 24 Dec 2026. Later app decisions are recorded outside this repo. Any that change how the app works are written into the task issue and the HOW entries.

New app decisions use DEC-BDG-001 onwards. Shared decisions stay in `docs/shared/decisions.md` (DEC-nn).

- One row per decision: **ID and title**, the decision, and why. Numbers are never reused.
- To change a decision, add a new one and mark the old one **Superseded**.

| ID | Decision | Why |
|---|---|---|
| **DEC-BDG-001 Progress page look** *(23 Dec 2026, #76, PR #96)* | A member's progress page opens with a summary strip. Complete themes are joined together. Each badge shows only the next award, not every award. Finished items show a neutral "✓ Complete" (no colour that reads as a warning or error) | Leaders see where a girl is at a glance, without a long list of awards she has already passed |
| **DEC-BDG-002 Members cards** *(23 Dec 2026, #73, PR #101)* | Each member's card shows a progress strip that fills from left to right (option A). Cards show no award | Progress is easy to compare across cards, and the cards stay short |
| **DEC-BDG-003 Guide links** *(24 Dec 2026, #107, PR #108)* | Each UMA, Skills Builder and Interest Badge can link to its guide, in Google Drive or as a public Girlguiding PDF. Links come in only through the catalogue import and are never committed to the repo. A name is clickable only when it has a guide. UMA and Skills Builder names are clickable only for owners; Interest Badge names are clickable for everyone. The guide page is not restricted, because the guides are public | Leaders reach the guide in one tap; real catalogue data stays out of this public repo (HOW-29) |
