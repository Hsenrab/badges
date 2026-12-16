# Badge Tracker

Badge Tracker

Created from app-starter.

For local development, set `DJANGO_DEVELOPMENT=1` to enable local-only defaults and connect to PostgreSQL on `127.0.0.1:5432` with database, user, and development password `postgres`. Set `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` to override the connection. The test database user must be allowed to create databases.

The dev stand-in requires `DJANGO_DEVELOPMENT=1` and refuses to start on Azure App Service. Real sign-in is not included yet; do not deploy this version.

Install dependencies with `python -m pip install -r requirements.txt`, run `python manage.py migrate`, then `python manage.py runserver` and open <http://127.0.0.1:8000/>.

Run `scripts/check` before pushing.
Run `scripts/check-all` before a feature pull request to main or in CI.

## First deploy

Before setting up Azure from your Windows laptop, install Azure CLI, GitHub CLI,
and the PostgreSQL 17 command-line tools. For PostgreSQL, run
`winget install --id PostgreSQL.PostgreSQL.17 --exact --source winget --interactive`,
choose Command Line Tools only, and add `C:\Program Files\PostgreSQL\17\bin` to
PATH. You do not need a local PostgreSQL server for Azure setup.

The Azure setup script and deployment workflow are not yet available. Do not
deploy until they and real sign-in have been added.

For recovery after deployment, see the [deploy recovery runbook](docs/runbook.md).

## Updating from the starter

Install Copier 9.19.1, then run `scripts/update-from-starter.sh` from the app.
It shows the current and latest release versions and updates to the latest
`vX.Y.Z` tag. To choose a release, pass `--vcs-ref vX.Y.Z`. Resolve any
conflicts before committing the update.

Choose Owner or View only on the test-person page. To switch, visit <http://127.0.0.1:8000/dev/people/> and choose the other person. The choice lasts for the browser session.

To use the dev container on Windows:

1. Install and start Docker Desktop, and install VS Code and its Dev Containers extension.
2. Open the generated app folder in VS Code and select **Dev Containers: Reopen in Container**.
3. Wait for the container to build and install dependencies and run migrations.
4. In the container terminal, run `python manage.py runserver 0.0.0.0:8000` and open <http://localhost:8000/>.

The app container runs as `linux/amd64`; ARM computers need x86-64 emulation in Docker.
