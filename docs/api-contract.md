# First API contract

Base URL: `/api` except the health probes, which are at the site root. Authenticated routes require `Authorization: Bearer <access>`.

Error body:

```json
{
  "traceId": "…",
  "code": "VALIDATION_ERROR",
  "message": "Invalid input.",
  "fieldErrors": {"email": ["This field is required."]}
}
```

`401` uses `UNAUTHORIZED`, `TOKEN_EXPIRED`, or `TOKEN_NOT_VALID`. `403` is `FORBIDDEN`. A missing workspace for a non-member is `404` `NOT_FOUND`.

## Health

| Method | Path | Auth | Meaning |
|---|---|---|---|
| GET | `/health/` | no | Liveness. `{ "status": "ok" }` when the process is up. |
| GET | `/ready/` | no | Readiness. `200` when database, Redis, broker, and a worker answer. `503` otherwise. |

## Auth and profile

| Method | Path | Body / result |
|---|---|---|
| POST | `/api/auth/register/` | email, password, password_confirm |
| POST | `/api/auth/verify-email/` | token from the verification email |
| POST | `/api/auth/login/` | email, password → access and refresh |
| POST | `/api/auth/refresh/` | refresh → access |
| POST | `/api/auth/logout/` | refresh (blacklisted) |
| POST | `/api/auth/password/reset/` | email |
| POST | `/api/auth/password/confirm/` | token, password |
| GET, PATCH | `/api/me/` | locale, timezone, notification_preferences |

## Workspaces

Roles: `owner`, `admin`, `editor`, `viewer`. Invites cannot grant `owner`.

| Method | Path |
|---|---|
| GET, POST | `/api/workspaces/` |
| GET, PATCH, DELETE | `/api/workspaces/{workspaceId}/` |
| GET | `/api/workspaces/{workspaceId}/members/` |
| POST | `/api/workspaces/{workspaceId}/invites/` body `{ "email", "role" }` |
| POST | `/api/workspaces/invites/accept/` body `{ "token" }` |

## Jira

`api_token` is write-only. Responses include `has_api_token`.

| Method | Path |
|---|---|
| GET, POST | `/api/workspaces/{workspaceId}/jira-connections/` |
| GET, PATCH | `/api/workspaces/{workspaceId}/jira-connections/{connectionId}/` |
| POST | `…/deactivate/` |
| POST | `…/test/` |
| GET | `…/metadata/` |
| POST | `…/sync-metadata/` |
| GET | `/api/jira/guides/` |
| GET | `/api/jira/guides/{slug}/` |

Interactive schema: `/api/docs/`.
