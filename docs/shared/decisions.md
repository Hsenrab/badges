# Shared Decisions

**Version 1.9 · 8 December 2026 · From the app-starter; apps receive updates through Copier**

Related: [Architecture](architecture.md). How I Work and Plan are my personal planning documents, kept outside the repos.

- One row per decision: **ID and title**, the decision, and why. Numbers are never reused.
- To change a decision, add a new one and mark the old one **Superseded**.
- Detail lives in [Architecture](architecture.md) or How I Work; this log only records the choice.
- Decisions that affect only one app live in that app's `docs/decisions.md`, keeping their numbers; new app-only decisions start at DEC-100 (DEC-69).

All decisions below were agreed on 6 December 2026 unless marked otherwise (e.g. *(7 Dec)*).

---

## Foundations

| ID | Decision | Why |
|---|---|---|
| **DEC-01 Clean starts** | All three apps are rewritten from scratch; nothing to migrate | Journey v1 became slow to change; the others have no users |
| **DEC-02 Design for all three** | The shared foundation is designed from all three apps' needs, then proven through real use | Avoids baking in one app's assumptions |
| **DEC-03 All-3 / 2 / 1 rule** | All 3 need it → shared. 2 → `shared/optional/`. 1 → stays in the app. Apps never share business logic | Keeps the starter light and no app forced into another's shape |
| **DEC-04 Four repos** | `app-starter`, `badges`, `yonder`, `outofmymind`, plus one project board | Each app small for Copilot and independent; no fifth repo |
| **DEC-53 Repos** | All four repos are under my personal GitHub account; private for now *(7 Dec)* | A personal choice; nothing in the design depends on it, so they could be public |
| **DEC-58 Names** | Journey v2 is renamed **Yonder**. Repo, code folder and Django app share one lowercase name with no version: `badges`, `yonder`, `outofmymind`. The old repos are renamed `-v1` and archived. The board has no "App" field; it groups by repository | One name everywhere; versions in names age badly |
| **DEC-59 Merge commits only** | Pull requests (tasks into features, features into main) merge with a merge commit. Squash and rebase merging are switched off | Keeps the full history and shows clearly where each task and feature came in |
| **DEC-60 Board and approval** | One project board across all four repos: **Unrefined → Ready → In Progress → Done**, grouped by repository. GitHub's issue types (DEC-70), **Priority** and **Effort** only; no custom fields. Moving work to **Ready** is the approval; a `hold` label flags anything that should not start. Detail in How I Work | One place to approve, easy on a phone |

## Reuse and sync (Copier)

| ID | Decision | Why |
|---|---|---|
| **DEC-05 Copier from day one** | All apps are created and updated from a Copier template | It can update existing apps from newer template versions |
| **DEC-51 Template questions** | Name, title and description only. AI is always included and switched on or off per app | Nothing optional to test |
| **DEC-07 Copier is the only sync** | Workflows travel with the template like any other file | One update mechanism; each app adopts changes through a checked pull request |
| **DEC-08 One owner per file** | Each file belongs to the starter or the app, never both | Keeps Copier updates painless |
| **DEC-09 Shared files read-only in apps** | A check fails any app pull request that edits shared files, except template updates | Stops Copilot "helpfully" editing them |
| **DEC-76 Copier ownership rules** *(8 Dec, Copier spike)* | Files the app owns after creation (e.g. `README.md`, `docs/requirements.md`, `.github/copilot-instructions.md`) use **update-only `_exclude`** rules (`{% if _copier_operation == 'update' %}…{% endif %}`), present from the first release. Never `_skip_if_exists` (it recreates files the app deleted). `_exclude` repeats Copier's defaults (`.git`, `copier.yml`, …). The template provides `.copier-answers.yml.jinja`. Copier pinned (9.19.1 tested) | Tested: shared files update; app-owned files untouched, even when deleted |
| **DEC-77 Check for conflicts after every update** *(8 Dec, Copier spike)* | `copier update` reports success even when there are conflicts, so after every update run `git diff --name-only --diff-filter=U` and stop if it lists anything. Any future automation does the same | Conflicts are otherwise easy to miss |
| **DEC-78 Starter repo is public** *(8 Dec)* | `app-starter` is public, so Copier and GitHub Actions fetch it with no credentials. Never put a token in a template URL (Copier saves it in the answers file). App repos may stay private | No keys or tokens to manage; the starter holds no secrets (DEC-66) |
| **DEC-80 Line endings** *(8 Dec)* | The starter ships a `.gitattributes`: LF for text, CRLF for `.ps1`, images binary, the vendored skill folder marked `linguist-vendored` | Windows laptop, Linux dev container and Copilot; avoids noisy diffs and broken scripts |
| **DEC-10 Starter tested and versioned** | Starter CI generates and checks apps before each tagged release (`0.x` while young), with a changelog | One broken release would break all three apps |
| **DEC-73 Starter in two versions, two tracks** *(8 Dec)* | **v0.1 "works on my laptop":** app template and dev container, checks, Copilot set-up, repo rules. **v0.2 "on Azure":** sign-in and deploy. Track A (docs, GitHub settings, Copier, Look and feel spikes, then v0.1) and Track B (Deploy and restore, then Sign-in spikes, then v0.2) run in parallel. v0.2 builds on the v0.1 template, not on spike code. Everything else still arrives when an app needs it | The first badges epic only reads imported data, so it needs no Azure; the Azure unknowns still get answered early |
| **DEC-74 In Progress limit** *(8 Dec)* | One "me" item in progress at a time (a spike or by-hand task), plus 2–3 Copilot tasks. When short of time, Track A first | Hobby time is evenings and weekends; too much half-done is the real risk |

## Documentation

| ID | Decision | Why |
|---|---|---|
| **DEC-12 Repo docs in Markdown** | Repo docs are Markdown in the repo; the Journey v2 Word documents are converted once, then archived | Copilot can read them; versioned with the code |
| **DEC-13 Repo doc structure** | `README.md`; `docs/requirements.md`, `how-it-works.md`, `design.md`, `decisions.md`, `docs/shared/`; `specs/` for big features | Separates what is true now from what changed |
| **DEC-69 Shared and app decisions** *(7 Dec)* | Shared decisions live in the starter-owned `docs/shared/decisions.md` and keep their DEC numbers; each app's own go in its `docs/decisions.md`, numbered from DEC-100. App-only decisions already made (DEC-31, DEC-34, DEC-56, DEC-57) move to their app's file and keep their numbers | One owner per file (DEC-08); numbers never clash |
| **DEC-14 "How it works"** | Behaviour is described in present tense in `how-it-works.md` | Plain words; not confused with instructions |
| **DEC-15 IDs with titles** | HOW-xx, SHARED-xx, DEC-xx, always with a short title; numbers never reused | Stable references that are still readable |
| **DEC-16 "Shared", not "platform"** | The shared folders are called `shared` | Plainer language |
| **DEC-36 Planning docs outside repos** | These planning documents stay personal, outside the repos | They're for planning; repos hold what apps and Copilot need |
| **DEC-54 Simple docs** | Four planning documents (How I Work, Plan, Architecture, Decision Log). All docs: short, plain words, one fact in one place, link don't repeat, delete when stale | The same simplicity as the code |

## Working with Copilot

| ID | Decision | Why |
|---|---|---|
| **DEC-17 Instruction file split** | App-owned `copilot-instructions.md`; starter-owned `shared*.instructions.md` and a review-only file; each one page | All loaded automatically; Copier updates stay conflict-free |
| **DEC-18 Checks over instructions** | Checkable rules become checks. Repeated mistakes → check, then better example, then one instruction line | Checks are guarantees; long instructions make Copilot less reliable |
| **DEC-62 Modern Web Guidance** *(7 Dec)* | Copilot **must** use Chrome's Modern Web Guidance skill for all HTML, CSS and browser work, together with our stylesheet rules. The starter installs a pinned version in every repo, plus Node.js 22 in the dev container and Copilot setup steps for its tool; updates arrive through Copier. The Look and feel spike confirms Copilot on GitHub picks it up | Stewarded by the Chrome, Edge, Firefox and MDN teams. Chrome reports 91% of checks passed with it against about 51% unguided; pairing it with your own design rules worked well for others |
| **DEC-79 How Modern Web Guidance is installed** *(8 Dec, Look and feel spike)* | The skill (v1.0.4) is **committed** in `.github/skills/modern-web-guidance/` with its licence, copied from the tagged release archive (the official installer fails in Copilot's sandbox). The starter edits its `SKILL.md` so its helper tool runs at the same pinned version, not `@latest`. Kept as files, not installed at run time, because Copilot code review and VS Code don't run setup steps | Tested by Copilot: pinned, no firewall warnings. Copilot refused to start a page task without it |
| **DEC-87 Look and feel findings** *(8 Dec, Look and feel spike)* | Confirmed: Copilot uses the Modern Web Guidance skill from the repo (it refused to start a page without it). **JavaScript:** none, except a few lines to open a native `<dialog>` (`showModal()`), until the HTML-only way is Baseline Widely available. **Print:** one shared `print.css` with `@page { size: A4 portrait; margin: 12mm }`, one record per page (`break-before: page`), `break-inside: avoid` on cards, notices and table rows, buttons and navigation hidden, `print-color-adjust: exact`; chips never shrink or wrap. Printing needs **100% scale and "Background graphics" ticked** in the browser, so printable pages show that hint on screen (never printed). The spike's stylesheets are the starting point for the real shared stylesheet | Tested on a sample page, on my iPhone and in Edge's A4 print preview |
| **DEC-63 `check`, `check-all` and test areas** *(7 Dec)* | `check` (format, lint, **all** tests) on task pull requests; `check-all` on the feature pull request to main and in CI; Copilot runs the same. Every test has at least one **area label** (pytest marker, e.g. `login`, `map`, `database`): shared areas registered by the starter, app areas (about 5–8) by each app; unknown labels fail; `check-all` fails an unlabelled test | Simple: everything runs every time. Labels let tests be split by area later without re-sorting them |
| **DEC-20 Reference example** | One small feature built exactly as wanted, in every app (see DEC-42) | Copilot copies what it can see |
| **DEC-21 Three layers of review** | Required checks are the gate; Copilot code review advises; I review the feature | Copilot review can't block merges |
| **DEC-81 GitHub repo settings** *(8 Dec, from docs; GitHub settings spike not run)* | **All four repos:** merge commits only; auto-merge allowed; head branches deleted after merge; Copilot's **Require approval for workflow runs** off. **`main` ruleset:** pull request required with **0 approvals** (as the only person, I can't approve my own or Copilot's pull requests), `check-all` required, no force-push or deletion; **clicking Merge is my review**. **`feature/*` ruleset:** `check` required; Copilot code review automatic on every push (comments only). I enable auto-merge on task pull requests. If Agent Merge won't work on task pull requests (GitHub doesn't support it on stacked pull requests), I ask `@copilot` in the pull request to fix failures instead | Solo-repo standard; safe because no secrets are stored in GitHub (DEC-66) and deploys trust `main` only (DEC-82) |
| **DEC-82 Deploys trust main only** *(8 Dec)* | The Azure sign-in GitHub Actions uses for deploys only accepts runs from `main` (or a `production` environment), never other branches | Workflows on Copilot's branches run without my approval (DEC-81), so they must never be able to reach Azure |
| **DEC-44 Twice-a-day visits** | I visit once or twice a day; Copilot works between visits | That's the time I have |
| **DEC-45 Feature branches** | Each feature has a branch. Tasks merge into it when checks pass. Only I merge to main, after the review pack. Merging is the release. Bugs and tiny tweaks go straight to main via a small pull request I review | Main only ever changes with my review; one review per feature |
| **DEC-46 Review pack** | Each feature pull request has a generated pack: summary, try-it steps, HOW before/after, tests, "look closely at", things to know, tasks | I can review quickly without following every detail |
| **DEC-47 Parallel work** | Badge tracker alone until its first feature merges; then all three in parallel. Up to 2 tasks in flight per feature; about 6 tasks per feature at most; 1–2 open features per app | The limit is my review time, not agents |
| **DEC-48 Tools** | VS Code (Agents window, Pull Requests and Issues extension with saved lists); GitHub Mobile; github.com for settings | I know VS Code; the Copilot app adds little |
| **DEC-71 Assign by hand first** *(7 Dec)* | Day one: Agent Merge, Copilot code review (advice only) and the smoke test in CI. I assign tasks to Copilot by hand. Next-task pick-up (Tasks with a parent Feature only) and the daily summary are added when doing it by hand feels like a chore | Two fewer workflows to build before any app exists; assigning is two taps on my phone |
| **DEC-72 Copilot skills** *(7 Dec)* | In every repo: Modern Web Guidance (DEC-62) and our own `finish-a-task` skill. Microsoft's Azure skills on my laptop only, installed before the deploy spike. Outside skills are pinned, reviewed before use, and never pre-approved to run commands. More skills only when Copilot repeats a mistake | Skills load only when relevant, keeping instruction files to one page |

## Planning work

| ID | Decision | Why |
|---|---|---|
| **DEC-70 Epics, features, tasks** *(7 Dec)* | Three issue levels: **Epic** (a bigger goal; the one type added to GitHub's defaults), **Feature** (something a user can do; own branch), **Task** (one pull request; replaces the word "slice"). Spikes and template updates are Tasks with a title prefix; a Task without a parent feature goes straight to main with my review. Detail in How I Work | Plain, familiar words; epics group features without adding process |
| **DEC-23 Just-in-time tasks** | Break down only the next feature; 2–3 ready tasks per app, no more than about 5 | Tasks written too early go stale |
| **DEC-83 A task fits one Copilot session** *(8 Dec)* | Copilot's cloud sessions stop after 59 minutes (a hard limit). Every Copilot task is sized to finish in about 30–40 minutes of its work, and says so: "if short of time, commit what works and list what's left in the pull request description". If a session ends unfinished, I comment `@copilot continue: <what's left>` on the pull request, which starts a fresh session | The sample-page session ran out before finishing its description, screenshots and checks |
| **DEC-84 Starter builds on main until v0.1** *(8 Dec)* | Until the starter's first tag (v0.1), its task pull requests go straight to `main`; no feature branches in `app-starter`. Apps only ever use **tagged** starter versions, so an unfinished `main` never reaches them. Apps keep feature branches (DEC-45) | Feature branches added a base-branch choice and catch-up merges to every task with no benefit before release |
| **DEC-85 Hands-off task chain** *(8 Dec)* | Per feature I only move it to Ready and merge the feature pull request. In between: (1) **auto-merge** of task pull requests once `check` passes, Agent Merge fixing failures; (2) a small workflow that, when a task pull request merges, **assigns the next open sub-issue** of the same feature to Copilot with the right base branch. Built as part of the next starter feature, with `check`. Tasks are sized for one session from the start (DEC-83), never split afterwards | Starting and merging every task by hand was the main chore |
| **DEC-86 One narrow GitHub token** *(8 Dec, exception to DEC-66)* | The task chain needs a token, because the built-in workflow token can't assign Copilot. One **fine-grained** personal access token, limited to my four app repos, **issues and pull requests only**, with an expiry date (renewed by hand), stored as a repository secret. No Azure or other secrets in GitHub | The only way to start Copilot from a workflow; scoped so a leak can't touch code settings or Azure |
| **DEC-89 Copilot marks its own task ready and gets reviewed** *(9 Dec)* | Copilot's task pull requests start as Draft with a `[WIP]` title. When Copilot finishes, it drops `[WIP]` from the title. A small part of the task-chain workflow spots that, marks the pull request **Ready for review** and asks **Copilot code review** for one review. If Copilot later fixes things and drops `[WIP]` again, it asks for one more review. No reviews of drafts or of every push; automatic review in my personal settings stays **off**. Runs on `pull_request_target` (code already on main), only for `copilot/` branches in the same repo, never checks out pull request code, uses `COPILOT_ASSIGN_TOKEN` (DEC-86). **Severity (9 Dec):** the fix request covers comments rated **High** (always fixed) and **Medium** (Copilot decides; any Medium it doesn't fix is listed in the pull request description with a one-line reason). **Low** comments aren't sent for fixing; the workflow lists them in one comment for me to skim. No High or Medium comments means no fix round. A comment with no severity counts as Medium. **Follow-ups (9 Dec):** review comments that are worth doing but shouldn't hold up the task (Out of scope, Needs a decision, Too big for the benefit, or a High in code the pull request didn't change and not about security) are marked Follow-up = yes in the pull request description. When the pull request merges, the workflow creates one issue per row (label `from-review`, plus `high` for Highs), skips duplicates, links the pull request, and does **not** assign Copilot or add it to the task chain: I sort them. Rules live in `.github/instructions/shared-review-fixes.instructions.md`. | No clicks from me, one review per finished piece of work. The coding agent can't mark its own pull request ready, and the review request has to come from me (the token), not the built-in workflow token |
| **DEC-24 "Scope exceeded"** | Copilot stops and proposes a split in the pull request; I create the tasks | Keeps tasks small |
| **DEC-50 Weekly "what annoyed me"** | One line a week; fix the biggest annoyance | Simpler than six measures |

## Former Spec Kit decisions

**DEC-96 No Spec Kit** *(20 Dec 2026, Hannah)*: Big features are shaped with the committee, HOW entries and detailed task issues.

| ID | Decision | Why |
|---|---|---|
| **DEC-26 When** *(replaced 20 Dec 2026 by DEC-96)* | Only for a new concept, more than 2 HOW entries, or anything shared | A clear trigger |
| **DEC-27 Flow-forward** *(replaced 20 Dec 2026 by DEC-96)* | Finished specs are history and never edited; `how-it-works.md` is the truth | Stale specs mislead Copilot |
| **DEC-28 One task at a time** *(replaced 20 Dec 2026 by DEC-96)* | Specs are split into task issues and built one task at a time | Whole-spec builds made huge pull requests in Journey |
| **DEC-29 Copier owns `.specify/`** *(replaced 20 Dec 2026 by DEC-96)* | Spec Kit is installed and upgraded only in the starter, at a pinned version | Two tools managing the same files would conflict |
| **DEC-30 No Spec Kit extensions** *(replaced 20 Dec 2026 by DEC-96)* | Not `taskstoissues` or `agent-context` | Too fine-grained; I manage the instructions myself |

## Apps

App-only decisions are in each app's `docs/decisions.md` (DEC-69):

| App | Decisions |
|---|---|
| `badges` | DEC-31 member IDs, DEC-56 facts and data, DEC-100 reports first |
| `outofmymind` | DEC-34 MVP, DEC-57 calendar stays in the app |

## Architecture

| ID | Decision | Why |
|---|---|---|
| **DEC-37 Hosting, database, AI** | One shared App Service plan (Basic, kept warm); one PostgreSQL server with a database per app (30-day automatic backups plus hand exports); one Foundry project with an agent and cost cap per app; Bicep with GitHub Actions; shared infrastructure in `app-starter/shared-infra/`; one region | Mainstream Azure pattern; well within $100 a month |
| **DEC-38 Sign-in** | App Service built-in sign-in with personal Google or Microsoft accounts; invitation list per app with Owner or View only; levels enforced on the server; a dev-only stand-in that can never run in Azure. *(7 Dec)* People are stored with the provider's account ID as well as the verified email | Simplest for a hobby project; Azure maintains it |
| **DEC-39 Framework and screens** | Django; server-built pages with HTMX for small interactive bits; phone-first in the browser; no offline; look and feel in DEC-61 | One codebase per app; patterns Copilot knows well |
| **DEC-98 HTMX for pick lists** *(21 Dec)* | Use HTMX 2.0.8 for live filtering in the shared pick list. Store the pinned distribution and licence in the starter; forms continue to work without JavaScript. | Immediate feedback without a JavaScript build step or external service |
| **DEC-99 Inline colour variables** | Data may set a colour variable inline in shared patterns (for example, badge theme colours stored on each theme); no other inline styles are allowed. | Shared patterns need to display app data colours |
| **DEC-61 Look and feel** *(7 Dec)* | **No CSS library.** One shared stylesheet on modern native CSS: tokens, base element styles and about 10 named components; one optional stylesheet per app using the tokens; native `<dialog>`, `<details>` and popover before HTMX; browsers: Baseline *Widely available* | Pico is no longer maintained; native CSS now covers what libraries did; no dependency and no build step; Copilot writes plain CSS well when guided (DEC-62) |
| **DEC-75 Visual style** *(8 Dec)* | Follow the [shared style guide](style-guide.md) | A consistent look across apps |
| **DEC-94 Shared page patterns** *(20 Dec)* | Share only app-independent pieces needed by at least two of the three apps; app-specific pieces stay in their app. Borrow behaviour and accessibility from the GOV.UK Design System, but keep the starter's own look (DEC-75), not the GOV.UK website's look. Show shared patterns in the development gallery and document their use | One shared fix reaches all apps without imposing app-specific UI |
| **DEC-95 Heading font per app** *(20 Dec)* | A heading font per app is allowed, changing DEC-75's system-font-only rule. Body text keeps the system font; the setting will be built in UI 6 | Hannah chose to allow each app its own heading font |
| **DEC-97 Shared style guide** *(20 Dec)* | The [style guide](style-guide.md) is the one place for the shared look and page rules; each app's own look goes in its `docs/design.md` | One source of truth for shared visual rules |
| **DEC-40 Actions** | Each app's behaviour lives in minimal `@action` functions (read, propose, change), the one way in for screens, the AI and a future MCP server. No base classes, hooks or generated actions. *AI direct or via MCP: see DEC-64* | Same clean interface everywhere; access checked once |
| **DEC-65 Resource groups** *(7 Dec)* | One resource group for the shared parts, plus one per app; everything tagged by app | Lets each app's deploy identity be limited to its own group |
| **DEC-66 No passwords or stored secrets** *(7 Dec)* | GitHub Actions signs in to Azure without a stored secret; apps reach their database by managed identity; the sign-in providers' client secrets are set by hand in Azure, never in GitHub | Nothing secret to leak from the repos |
| **DEC-67 One environment** *(7 Dec)* | Live only; no staging. The safety net is the checks, my review, and a saved restore point before every deploy (DEC-88) | A second environment doubles cost and upkeep for 1–2 users |
| **DEC-68 Cost controls** *(7 Dec)* | The AI cost cap is our own code; Azure budgets only alert. Monitoring data has a daily cap | Azure budgets can't stop spending |
| **DEC-88 Safety net before a deploy** *(9 Dec)* | PostgreSQL stays on the cheapest **Burstable** tier. Before each deploy the workflow checks the server is ready and saves the current UTC time in the run summary as that deploy's **restore point**; the deploy stops if the check fails. Automatic backups (30-day retention) let me restore to that time. No on-demand backups. A test restore server is deleted straight after use | Burstable can't take on-demand backups and the bigger tier costs many times more. Automatic backups already allow restore to any point (up to 5 minutes' data loss) |
| **DEC-64 AI and MCP deferred** *(7 Dec)* | Whether the AI calls actions directly or through the MCP server is decided when the AI foundation is built | No AI yet; decide with real needs in front of us |
| **DEC-41 AI foundation** | Shared from the start, built soon after the first features: read and propose actions only, a person confirms changes, answers show sources, web page → proposed record, search by meaning in PostgreSQL, cost cap and off switch per app | One safe, testable pattern for all three |
| **DEC-42 Code layout** | Standard Django layout; everything from the starter under `shared/` (optional parts in `shared/optional/`); app code in `<app>/`; shared folders created only when first needed; reference example in every app, off in Azure | Predictable for Copilot and for me after a break |
| **DEC-43 Tooling** | pip with pinned versions (shared and app requirement files); Ruff; pytest; real PostgreSQL in tests; a shared dev container; no JavaScript build step (Node.js only for Copilot's guidance tool, DEC-62); no type checking for now | Tools I know or the mainstream default |
| **DEC-55 Subscription** | My personal Visual Studio subscription's Azure credits, in my own tenant, treated as personal dev/test. Nothing hard-coded, so an app can move to another subscription later | Free for hobby use; easy to move if an app becomes serious |

---

## Superseded

| ID | Was | Replaced by |
|---|---|---|
| DEC-06 | Five template questions, including "use AI?" | DEC-51 |
| DEC-11 | Template updates automated from v0.4 | DEC-49, now DEC-71 (automate only when it hurts) |
| DEC-25 | Slices merge to main; unfinished screens hidden | DEC-45 |
| DEC-22 | Feature, slice, spike | DEC-70 (epics, features, tasks) |
| DEC-33 | Apps one after another | DEC-47 |
| DEC-35 | Six weekly measures | DEC-50 |
| DEC-32 | Compare imported and calculated badge records | DEC-56 (the spreadsheet imports as events) |
| DEC-19 | `check` runs tests for the changed area only | DEC-63 (all tests, labelled by area) |
| DEC-52 | Tiny starter v0.1 with five things | DEC-73 (v0.1 on my laptop, v0.2 on Azure) |
| DEC-49 | Day-one automation including daily summary and next-slice pick-up | DEC-71 (assign by hand first) |
