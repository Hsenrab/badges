# Architecture

**Version 1.7 · 8 December 2026**

How the badge tracker (`badges`), Yonder (`yonder`) and outofmymind (`outofmymind`) are built. Shared decisions and their reasons are in [decisions.md](decisions.md) in this folder; each app's own decisions are in its `docs/decisions.md`.

---

## 1. What the apps share

| Needed by | Where | Contents |
|---|---|---|
| **All three** | `shared/` | Sign-in and two access levels (Owner, View only) · each app's data private to it · backups and restore · import/export (preview, then all or nothing) · deployment · phone-first pages · "changed by / when" on every record · actions · AI foundation · web page → proposed record · Copilot instructions, checks, reference example · shared stylesheet · Copilot skills |
| **Two** | `shared/optional/` | Nothing yet. Created when two apps first share an optional part |
| **One** | The app | Yonder: map and places · outofmymind: nested storage locations, calendar · badge tracker: programme catalogue, events and calculated progress |

**Not included:** file attachments (links only), emails and notifications, full change history and undo, multiple units or organisations.

---

## 2. Constraints

| | |
|---|---|
| Budget | **$100 a month** for Azure hosting, database and AI (GitHub Copilot separate). Azure budget alert at 80%: Azure budgets **only alert**, they never stop spending. The AI cost cap is our own code (section 8) |
| Azure | My personal Visual Studio subscription, in my own tenant, treated as personal dev/test. One region, where the Foundry models needed are available. Subscription, region and names are settings, so an app can move later |
| Availability | Apps kept warm; no uptime guarantee needed |
| Environments | **One** (live). No staging: the safety net is the checks, my review before merge, and a backup before every deploy |
| Backups | Automatic, 30-day restore window, plus hand exports at important moments |
| Users | 1–2 per app, personal Google or Microsoft accounts |

---

## 3. Azure

```mermaid
flowchart TB
    subgraph S[Shared resource group: app-starter/shared-infra, deployed by hand, rarely]
        P[App Service plan]
        D[PostgreSQL server]
        F[Foundry project]
        M[Monitoring, daily data cap + budget alert]
    end
    subgraph A[Each app's resource group: infra/, deployed on merge to main]
        W[Web app + its database + identity + AI agent and cost cap]
    end
    W -. uses .-> S
```

| Part | Design |
|---|---|
| Hosting | One shared App Service plan (Basic); each app is its own web app, kept warm |
| Database | One PostgreSQL flexible server (smallest tier); one database per app. Each app signs in to its database with its **managed identity**; no passwords |
| AI | One Foundry project; one agent and cost cap per app; model names are settings |
| Infrastructure | Bicep, deployed by GitHub Actions, which signs in to Azure without a stored secret. Per-app Bicep comes from the starter and refers to shared resources as existing; each app adds a parameters file and optional extras (e.g. Yonder's map) |
| Access | Each app's deploy identity can change only its own resource group and database |
| Resource groups | One for the shared parts, plus **one per app**; everything tagged by app. The deploy spike checks an app's web app can use the plan in the shared group |
| Secrets | None stored in GitHub. The sign-in providers' client secrets are set by hand in Azure, once per app |
| Deploy sign-in | GitHub Actions signs in to Azure without a secret, and Azure only accepts that sign-in from `main` (DEC-82) |
| Monitoring | One shared workspace with a **daily data cap**, so a noisy app can't run up the bill |
| Deploy | Backup → infrastructure → database changes → code → "does it load and sign in" check. A failed backup stops it |
| Restore | Restores the whole server to a new copy; take the one app's database from it. Hand exports cover a single app |

Query Store stays off on the shared server; set-up checks that it is off and holds no data.

---

## 4. Code layout

**S** = from the starter (updated by Copier, never edited in the app) · **A** = the app's own.

```
README.md                    A
.copier-answers.yml          S   never edit by hand
.gitattributes               S   line endings (DEC-80)
.devcontainer/               S   ready-made VS Code environment
.github/
  copilot-instructions.md    A
  instructions/              S   shared Copilot instructions
  ISSUE_TEMPLATE/            S
  pull_request_template.md   S   includes the review pack
  workflows/                 S   check, deploy; daily summary and pick-up added when needed (DEC-71)
    copilot-setup-steps.yml  S   Copilot's ready-made environment
  skills/modern-web-guidance/ S  Chrome's Modern Web Guidance skill v1.0.4, copied from spike-look-and-feel
  skills/finish-a-task/      S   our own: what "done" means for a task
.vscode/settings.json        S   saved issue and pull request lists
docs/
  requirements.md            A
  how-it-works.md            A
  design.md                  A
  decisions.md               A   this app's own decisions
  shared/                    S   this document, shared decisions, shared behaviour, operations
infra/
  main.bicep                 S
  app.parameters.json        A
  extras.bicep               A   optional
requirements/shared.txt      S   shared packages
requirements.txt             A   starts with -r requirements/shared.txt
manage.py                    S
config/
  settings.py, urls.py       S
  app_settings.py            A
shared/                      S
  access/                    S     sign-in, invitation list, levels, dev stand-in
  actions/                   S     @action, the action list, access checks
  ai/                        S     Foundry, tools from actions, cost cap, web-page fetch
  records/                   S     "changed by / when"
  import_export/             S     preview, then all or nothing
  ui/                        S     layout, forms, error pages, confirm screen, shared stylesheet
  ops/                       S     health check, backup
  example/                   S     reference example (off in Azure)
<app>/                       A   e.g. yonder/
  models.py
  actions/                         one file per area
  views.py, urls.py                thin: call actions, show pages
  templates/<app>/
  static/<app>/app.css             optional; uses the shared tokens
  ai.py                            what this app's AI may read and propose
  import_export.py                 this app's import/export
tests/
  shared/                    S
  <app>/                     A     mostly action tests
```

- Shared folders are created **when an app first needs them**; `access` and `example` exist from day one.
- The starter finds the app's parts by convention; it never edits app files.
- If `shared/optional/` is ever created, shared code outside it never depends on anything inside it.

### Adding menu links

Add `<app>/templates/nav.html` (for example `badges/templates/nav.html`) with
links for the shared menu. This replaces the starter's empty default. To show
a link only to Owners, wrap it in `{% if person.level == "owner" %}` and
`{% endif %}`. Actions must still enforce access themselves.

---

## 5. Pages

- **Django**, pages built on the server; **HTMX** only for small interactive bits; only Yonder's map uses a JavaScript component.
- **Phone-first**, in the phone's browser (iPhone); can be added to the home screen. No offline support.
- Getting a web page into Yonder: paste a link.
- Django's admin, Owner only, for fixing data; never for features.

**Look and feel**

| Part | Design |
|---|---|
| CSS library | **None.** One shared stylesheet in `shared/ui/` on modern native CSS |
| Shared stylesheet | **Tokens** (colours, spacing, type as CSS custom properties) · **base** styles for plain HTML elements · **10 named components**: header and navigation, card, button (main / secondary / danger), form row, compact table, progress bar, chip, notice (success / warning / error), empty state, dialog |
| Visual style *(DEC-75, DEC-97)* | Follow the [shared style guide](style-guide.md); app-specific choices go in `docs/design.md` |
| Accessibility | AA colour contrast, visible focus outline, respects "reduce motion" |
| App colours | An app's own colours (e.g. the six badge theme colours) are tokens in its `app.css`, never in the shared stylesheet |
| App styles | One optional `app.css` per app, using the shared tokens. In our own templates, no inline styles except setting a colour variable (`--card-colour`, `--bar-colour`, `--tag-colour`) from data. A vendored library, such as yonder's map, may set inline styles on its own elements. No other library's classes |
| Interactive bits | Native HTML first: `<dialog>`, `<details>`, popover; HTMX for the rest. The only JavaScript: a few lines to open a `<dialog>` (DEC-87) |
| Printing | One shared `print.css`: A4 portrait, 12 mm margins, one record per page, nothing split across pages, buttons and menus hidden, colours kept; chips never shrink. Printable pages show an on-screen hint: print at 100% with "Background graphics" ticked (DEC-87) |
| Browsers | Baseline *Widely available* (iPhone Safari and current desktop browsers); newer features only as an extra that can fail safely |
| Copilot | **Must use Chrome's Modern Web Guidance skill** for any HTML, CSS or browser work, together with our stylesheet rules. Committed in every repo by the starter at a pinned version (v1.0.4), with its helper tool pinned to match; updated through Copier (DEC-79) |

---

## 6. Sign-in and access

- **App Service built-in sign-in**, set up in the per-app Bicep, with **personal Google** and **personal Microsoft** accounts.
- **Invitation only:** each app has a list of email addresses, each Owner or View only, matched on the verified email the provider returns. Anyone else sees "no access".
- Each person is stored with the provider's **account ID** as well as the email, so a changed email doesn't break access. The sign-in spike checks both providers return a verified email.
- The providers' client secrets are set by hand in Azure, never stored in GitHub.
- Levels are checked **on the server**, inside actions.
- On a laptop and in Copilot's sandbox, a **dev-only stand-in** picks a test user. A check fails the build if it could run in Azure; the app trusts Azure's sign-in information only on Azure.

---

## 7. Actions

All of an app's behaviour lives in **actions**: the one way in for screens, the AI and a future MCP server.

```mermaid
flowchart LR
    UI[Screens] --> ACT[Actions]
    AI[AI] --> ACT
    MCP[MCP server, later] -.-> ACT
    ACT --> DB[(App database)]
```

```python
@action(kind="propose", level="owner")
def propose_idea(actor, url: str, note: str = "") -> IdeaProposal:
    """Turn a web page into a proposed Idea for the user to confirm."""
    ...
```

- An action is a **plain function** with `@action`: kind (**read**, **propose** or **change**), level needed, and its docstring as the description.
- The shared part only labels, lists and checks access, about a page of code. **No base classes, hooks, plug-ins or generated actions.**
- Screens hold no business logic. Access checks and "changed by / when" happen inside actions.
- Actions use the database directly; no extra layers.
- **Deferred until AI is added:** whether the AI calls actions directly or through the MCP server.

---

## 8. AI

| Part | Design |
|---|---|
| Shape | Each app declares what its AI may read, what it may propose, and its instructions (`<app>/ai.py`) |
| Data | Read and propose actions only; never the database directly |
| Answers | Show the records used; "I don't know" is fine |
| Changes | The AI proposes; a person confirms on one shared preview screen. Saved as "AI, confirmed by …" |
| Web page → record | The app fetches the page (limits, public addresses only) and extracts the text; the AI proposes a record. Page content is data, never instructions |
| Search by meaning | Inside PostgreSQL, outofmymind first |
| Control | Monthly cost cap per app, counted by **our own code** (AI pauses, the rest works), and an off switch per app |
| Quality | 10–20 test questions per app, run when the AI changes |

---

## 9. Tooling

| | |
|---|---|
| Python | Newest version App Service supports, pinned in one place |
| Packages | pip, pinned versions |
| Formatting and linting | Ruff |
| Tests | pytest with Django; real PostgreSQL in a container; mostly action tests. **Every test has at least one area label** (e.g. `login`, `map`, `database`) so tests can be split later. Shared areas registered by the starter, app areas (about 5–8) by each app; an unknown label fails |
| Laptop | Dev container (needs Docker) |
| Front end | No JavaScript build step. Node.js 22 is installed (dev container and Copilot setup steps) only so Copilot can run the Modern Web Guidance tool |
| `check` | Format, lint, **all** tests |
| `check-all` | `check` + every test labelled, missing database changes, shared-files check, stand-in guard, Bicep validation |

Label each test with `@pytest.mark.area_<area>` (or `pytestmark` for a whole module).
Add app area names to `<app>/areas.py`; shared areas are in `shared/areas.py`.
Older apps without `<app>/areas.py` use the app name as their area until they add the registry.

### Starter-only tests

Mark a test in `tests/shared/` with `@pytest.mark.starter_only` (or add it to
the module's `pytestmark`) when it checks only starter-owned code that no
app-owned change (settings, models, pages or app CSS) can affect. Keep its area
label: the starter's Check runs these tests with `--require-area`, while app
`check` and `check-all` skip them.

---

## 10. Proposals and imports

A **propose** action returns a `Proposal` (title, and lists `new`, `changed`, `skipped`, `problems` of `Row(label, detail, reason)`) and changes nothing. A **change** action applies it. One shared page, `shared/confirm.html`, shows the counts and rows with **Save** and **Cancel**.

Pattern (see `shared/example/`, "Import notes from CSV"):

1. The upload view calls `read_csv_files(request.FILES.getlist("files"), problems)` and keeps those inputs (not the result) in `request.session[key]`.
2. The confirm view returns `confirm_flow(request, propose, apply, key, back=url)`. `propose(inputs)` builds the `Proposal`; `apply(proposal)` calls the change action and returns saved counts. On Save, the proposal is rebuilt and applied by `apply_all_or_nothing`, so an error saves nothing.

## Changed by / when

Inherit `Recorded` (`shared/records`) in a model, and call `stamp(record, person)` in change actions just before `save()`. Never stamp in views.
