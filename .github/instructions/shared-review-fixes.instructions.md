---
applyTo: "**"
excludeAgent: "code-review"
---

# Fixing GitHub Copilot review comments

Use these rules when a pull request comment asks you to fix GitHub Copilot code review comments (DEC-89).

## By severity

| Severity | What to do |
|---|---|
| High | Fix it, unless it's about code this pull request didn't change and isn't about security or access: then don't fix it here, list it as a follow-up (see Reporting). Don't fix a High that is outside the security scope in `shared-review.instructions.md`, or is a narrower version of a point the owner accepted. List it under 'Review comments not fixed' with the reason 'Out of security scope', follow-up no. |
| Medium | Fix it if **any** "Fix" rule below applies, unless a "Don't fix" rule also applies. |
| Low | Don't fix. |
| No severity | Treat it as Medium. |

For an unlikely case, if a fix would add more than a few lines, don't fix it; list it under "Choices I made". Security, data loss and secrets keep their normal severity and fix rules.

## Medium: fix it when

| ID | Rule |
|---|---|
| FIX-1 | **Wrong result.** It points to a bug, crash, wrong number or lost data in a case that can really happen (for example an empty file, a bad CSV row or an import run twice). |
| FIX-2 | **Security or access.** It touches who can see or change what, tokens or secrets, workflows, Azure sign-in, database queries, or data read from uploaded files. |
| FIX-3 | **Breaks our rules.** It breaks a recorded decision (DEC-xx), a shared rule (SHARED-xx), or what the HOW-xx docs say the app does. |
| FIX-4 | **Weak tests.** New behaviour has no test, or a test can't fail. |
| FIX-5 | **Hard to change later.** It affects the data model or migrations, names other code relies on, the folder layout, or files the starter copies into every app. |
| FIX-6 | **Small and safe.** The fix is about 20 lines or fewer, stays in files this pull request already changes, and adds no new dependency. |
| FIX-7 | **Confusing after a break.** A name or a piece of logic would puzzle someone coming back after months away. |

## Medium: don't fix it when

| ID | Rule | Reason to give |
|---|---|---|
| SKIP-1 | It's style or preference only, and Ruff and the tests already pass. | Style |
| SKIP-2 | It adds complexity for a future that may never come: extra settings, layers, retries, caching, or scaling beyond one or two users. Simple wins. | Over-engineering |
| SKIP-3 | It belongs to a different task or feature. | Out of scope |
| SKIP-4 | It needs a new dependency or a design change. | Needs a decision |
| SKIP-5 | It goes against a recorded decision. The decision wins. | Conflicts with DEC-xx |
| SKIP-6 | The fix is big (over about 20 lines, or touches files outside this pull request) and none of FIX-1 to FIX-5 applies. | Too big for the benefit |

**When unsure:** fix it if it's small; otherwise list it.

## Reporting

Add this section to your reply comment on the pull request, even if it's empty:

```
### Review comments not fixed
| Severity | File and line | Comment (one line) | Reason | Follow-up |
|---|---|---|---|---|
| ... | ... | ... | Style / Over-engineering / Out of scope / Out of security scope / Needs a decision / Conflicts with DEC-xx / Too big for the benefit / Not in this change | yes / no |
```

**Follow-up = yes** only for: Out of scope, Needs a decision, Too big for the benefit, or Not in this change (a High in code this pull request didn't change). When the pull request merges, a workflow turns each "yes" row into an issue for me to sort out. Never "yes" for Style, Over-engineering, Out of security scope or Conflicts with DEC-xx.

For every Medium you did fix, mention the FIX rule in the commit message (for example "Fix empty-file import (FIX-1)").
