---
applyTo: "**"
---

# Shared instructions

- Follow the ownership map in `docs/shared/architecture.md`: never edit starter-owned files inside an app; change them in the starter instead. App-owned files include the app package, its tests, app docs, and `.github/copilot-instructions.md`.
- Put business logic in plain `@action` functions; check access inside each action.
- Give every test at least one area label and use real PostgreSQL in tests.
- Use the shared stylesheet and the Modern Web Guidance skill for HTML, CSS, and browser work. Do not add a JavaScript build step.
- Run `bash scripts/check` before finishing if it exists. Always finish with the finish-a-task skill (`.github/skills/finish-a-task/SKILL.md`). The pull request description must use its task-note headings exactly, including "Review comments not fixed", even when that section is empty.
