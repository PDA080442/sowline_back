# ADR 0001: Django, DRF, PostgreSQL, Redis, and Celery

## Status

Accepted

## Context

SowLine is a multi-tenant API that stores workspace membership, encrypts Jira credentials, and will run long imports. The first release needs a JSON API, background jobs, and a place to keep audit and health checks.

## Decision

- Django is the application and ORM. PostgreSQL is the system of record.
- Django REST Framework serves the JSON API. drf-spectacular publishes the OpenAPI schema.
- Redis is the cache and the Celery broker. Celery workers run Jira metadata sync and email.
- Jira API tokens are encrypted with Fernet before they are stored. Responses expose `has_api_token`, not the token.
- Errors use one payload: `traceId`, `code`, `message`, `fieldErrors`.
- `GET /health/` is liveness (process only). `GET /ready/` checks the database, Redis, the broker, and a worker.

## Consequences

- Local development is `docker compose` with Postgres, Redis, the web process, a worker, and MailHog.
- Tests run against SQLite with Celery eager and the locmem email backend. They do not call Jira.
- A later import pipeline can add apps without changing this stack.
