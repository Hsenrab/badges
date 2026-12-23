---
name: finish-a-task
description: Checklist for finishing a task pull request in this repository. Use it when planning a task, when about 40 minutes of the session have passed, and before saying a task is done. Covers the time limit, scope, checks, tests, docs, screenshots and the task note.
---

# Finish a task

A task is one issue -&gt; one pull request -&gt; one visible outcome. "Done" means every item below is true, or the pull request says clearly which one isn't and why.

## 1. Plan for the time limit

- Your session stops after **59 minutes**. Aim to finish in 40.
- Commit working steps as you go. Never leave the branch broken.
- At about **40 minutes**, stop adding and start finishing: run the checks, write the description.
- If you can't finish: commit what works, and list **What's left** in the pull request description so the next session can continue.

## 2. Stay in scope

- Before coding, read the task's "Rules this touches" and the Environment facts in `.github/copilot-instructions.md`; if the change conflicts with either, say so in the pull request and stop.
- Re-read the issue. Do only what it asks. Its **Out of scope** list is binding.
- If the task is bigger than the issue: stop, keep only the in-scope part, and add a **Scope exceeded** section with a proposed split into new tasks. Don't build the rest.
- Never edit files the starter owns from inside an app (`docs/shared/`, `shared/`, `.github/skills/`, `.github/instructions/`, ...). Shared changes belong in `app-starter`.
- If the issue builds on code that isn't on `main` yet, say so in the pull request and stop.

## 3. Checks pass

- Run `check` (format, lint, all tests). If this repo has no `check` yet, run the commands the issue gives.
- It must pass. Paste the last lines of its output into the pull request.
- Don't skip, weaken or delete a failing test to make it pass. If a test is wrong, say so in the task note.

## 4. Tests

- Every acceptance example in the issue ("Given... when... then...") has a test.
- Every new test has at least one **area label** (e.g. `login`, `map`, `database`). An unknown label fails `check`.
- Tests use the real PostgreSQL database, not mocks of it.

## 5. Docs

- If behaviour a user can see changed, update `docs/how-it-works.md`: present tense, an ID and short title per entry (e.g. `HOW-07 Recording an event`). Numbers are never reused.
- Don't edit `docs/requirements.md` or `docs/decisions.md`. Put anything that might need a decision under **Choices I made**.

## 6. Pages: show them

- For every visual change, attach screenshots at **390 px and 1280 px** (Playwright).
- For any page meant to be printed, also attach an **A4 portrait PDF** and check nothing is cut off or extends past the margins.
- Follow the shared stylesheet and the Modern Web Guidance skill: no inline styles, no CSS library, native elements first.

## 7. The pull request description

Use these headings:

```
## Summary
One or two sentences: what a user can do now.

## Task note
- What I did:
- Tests: Name every test added or changed and identify the acceptance example and area; never write "—" or "Not listed".
- Choices I made: (anything Hannah might want to decide differently)
- Look closely at: (1-3 places, and why)

### Review comments not fixed
| Severity | File and line | Comment (one line) | Reason | Follow-up |
|---|---|---|---|---|

## Check output
(last lines)

## Screenshots: 390 px
(A4 PDF also for printable pages)

## Screenshots: 1280 px

## What's left / Scope exceeded
(only if needed)
```

The task note is where the feature's review pack is built from, so keep it short and specific.
Under **Choices I made**, list deliberately unhandled edge cases, one per line.

## 8. Last step

- Remove `[WIP]` from the title.
- Make sure the description matches what the branch now contains.
