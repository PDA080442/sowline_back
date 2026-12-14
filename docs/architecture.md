# Architecture

```mermaid
flowchart LR
  spa[SPA on port 3000]
  api[Django API]
  db[(PostgreSQL)]
  redis[(Redis)]
  worker[Celery worker]
  beat[Celery beat]
  jira[Jira Cloud]

  spa --> api
  api --> db
  api --> redis
  beat --> redis
  worker --> redis
  worker --> db
  worker --> jira
```

| App | Role |
|---|---|
| `accounts` | Email login, profile, notification preferences |
| `tenants` | Workspaces, roles, invites |
| `jira` | Encrypted connections and cached metadata |
| `sources` | Files, Google Sheets, snapshots |
| `templates` | Versioned column-to-field mappings |
| `imports` | Dry-run, publish plan, history, locks, comments |
| `publishing` | Jira writes, rate limit, duplicate search |
| `audit` | Critical-action feed |
| `notifications` | In-app notices and email |
| `core` | Errors, trace id, health, request logs |

Publish reads the dry-run snapshot, so a later source edit does not change the plan the user approved. Errors use `{ traceId, code, message, fieldErrors }`.
