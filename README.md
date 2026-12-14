# SowLine backend

SowLine imports a backlog into Jira. This repository is the API: Django, Django REST Framework, PostgreSQL, Redis, and Celery. A workspace owns Jira connections. Members invite teammates. Jira API tokens are encrypted at rest and are not returned by the API.

## Run locally

Requirements: Docker with Compose.

```bash
cp .env.example .env
```

Set `SECRET_KEY` and `FIELD_ENCRYPTION_KEY` in `.env`. Generate the Fernet key with:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Start the stack:

```bash
make dev
```

The API listens on `http://localhost:8000`. MailHog is on `http://localhost:8025`. Apply migrations if the entrypoint has not already:

```bash
make migrate
```

OpenAPI is at `http://localhost:8000/api/docs/`.

Tests use SQLite and do not call Jira or SMTP:

```bash
DJANGO_SETTINGS_MODULE=config.settings.test python -m pytest -q
```

## Layout

| App | Responsibility |
|---|---|
| `accounts` | Register, login, email verification, profile |
| `tenants` | Workspaces, roles, invites |
| `jira` | Connections, connection test, cached metadata |
| `core` | Errors, trace id, health, structured logs |
| `sources`, `templates`, `imports`, `publishing` | Later import pipeline |

## Errors

Every error body is `{ "traceId", "code", "message", "fieldErrors" }`. Send `X-Trace-Id` to correlate a request. Authenticated routes use `Authorization: Bearer <access>`.

See `docs/api-contract.md` and `docs/adr/0001-django-drf-celery.md`.
