---
applyTo: "**"
excludeAgent: "coding-agent"
---

# Code review: what matters in this repo

A small hobby app built mostly by Copilot, reviewed by one person. Focus on problems that would be hard to spot or expensive to fix later. Group minor points into one comment.

## Realistic bar

- Rate by real likelihood for a solo hobby app with one or two users. Unlikely edge cases, such as odd names, races needing two people, or hand-edited files, are Low.
- Never comment that something can only be verified live or that mocked tests can't prove it; that is expected for workflow changes.
- After a fix round, comment only on regressions caused by the fix or new High issues. Don't reopen points listed under "Choices I made".
- Security, data loss and secrets keep their normal severity.

## Always flag (High)

- **Secrets:** passwords, keys, tokens or connection strings in code, config, tests or workflows.
- **Access:** an action without `@action(kind=..., level=...)`, an access check done in a view instead of inside the action, or a View-only person able to change data.
- **Dev stand-in:** anything that could let the dev stand-in sign-in run on Azure, or that trusts sign-in headers outside Azure.
- **Data loss:** a database change that drops or rewrites data without a migration, or records the app's docs say are never deleted being edited or deleted.
- **Stored totals:** values that can be calculated from stored records (totals, progress) being stored as well, where they can drift.
- **Workflows:** changes in `.github/workflows/` that add permissions, secrets, or deploy from a branch other than `main`.

## Flag (Medium)

- **Ownership:** an app pull request editing starter-owned files (`docs/shared/`, `shared/`, `.github/skills/`, `.github/instructions/`, `.devcontainer/`, `copier.yml`).
- **Scope:** changes the linked issue didn't ask for, or anything in its "Out of scope" list.
- **Tests:** new behaviour without a test, a test without an area label, mocks of the database instead of the real PostgreSQL, or a test weakened or skipped to make it pass.
- **Docs:** user-visible behaviour changed but `docs/how-it-works.md` not updated.
- **Pages:** inline styles, CSS library classes, JavaScript where a native element (`<dialog>`, `<details>`, `<progress>`) would do, missing labels, or content that can be wider than a 390 px screen or an A4 printed page.
- **UI:** compare screenshots and markup with `docs/shared/style-guide.md`; flag oversized controls, browser-default frames, filters without “Showing N of M”, and long unfolded lists.
- **Simplicity:** new base classes, plug-in systems, extra layers between actions and the database, or a new dependency without a stated reason.

## Don't comment on

- Formatting and import order (Ruff handles them).
- Naming preferences, unless a name is actually misleading.
- Vendored files in `.github/skills/modern-web-guidance/`.
- Generated migrations, unless they lose data.
