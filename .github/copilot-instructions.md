# Badge Tracker

Badge Tracker

## Documentation
- Read `docs/requirements.md` for requirements.
- Read `docs/how-it-works.md` for behaviour.
- Read `docs/design.md` for design.
- Read `docs/decisions.md` for app decisions.
- Read `docs/shared/` for shared architecture and decisions.
- Follow `.github/instructions/shared.instructions.md`.

## Environment facts

- The generated app's dev container installs Python packages with `pip install --user`.
- Starter-owned files must not be changed in an app outside a starter update; `check-all` rejects such changes.
- Apps use tagged starter releases (DEC-84).
- In app-starter, the current CI does not sign in to Azure. The task chain uses `COPILOT_ASSIGN_TOKEN` in the `task-chain` environment; its next-task and follow-up jobs run on `main`.
- When a Copilot pull request changes workflows or actions, the task chain asks for Check to be approved by hand instead of starting it automatically.
