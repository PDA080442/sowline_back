# SowLine backend

SowLine turns a spreadsheet backlog into Jira issues. This repository is the API: Django, Django REST Framework, PostgreSQL, Redis, and Celery. A workspace owns Jira connections, import templates, dry-runs, and publishes. Jira API tokens are encrypted at rest and are not returned by the API.

The SPA is a separate frontend repository. Local CORS allows `http://localhost:3000`.

## Run locally

Requirements: Docker with Compose.

```bash
cp .env.example .env
make dev
make migrate
make seed
```

`make dev` starts PostgreSQL, Redis, MailHog, the API on port 8000, a Celery worker, and Celery beat. Data volumes survive `make down`. `make clean` removes them.

Generate `FIELD_ENCRYPTION_KEY` before storing real Jira tokens:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

OpenAPI: `http://localhost:8000/api/docs/`. MailHog: `http://localhost:8025`.

Tests use SQLite and do not call Jira or SMTP:

```bash
DJANGO_SETTINGS_MODULE=config.settings.test python -m pytest -q
```

## Demo login

`make seed` is idempotent. It creates a local user and a finished dry-run. The Jira token it stores is the placeholder `demo-not-a-real-token`.

| | |
|---|---|
| Email | `demo@sowline.local` |
| Password | `sowline-demo` |
| Workspace | Sowline Demo |
| Template | Sprint backlog |

Walkthrough: `docs/demo.md`. Shape of the system: `docs/architecture.md`.

## Health

| Path | Meaning |
|---|---|
| `GET /health/` and `GET /health/live/` | Process is up |
| `GET /ready/` and `GET /health/ready/` | Database, Redis, broker, and a worker |

## Release

`.github/workflows/pytest.yml` runs the suite on every push and pull request. `.github/workflows/release.yml` runs checks, `check_migrations`, and a local image build on `dev`. Deploy jobs run only from a manual dispatch with `deploy` set, and they print a placeholder. They do not call a host.

Schema changes and rollback: `docs/runbooks/migrations.md`.
