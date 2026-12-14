# Demo script

Use this after `make dev`, `make migrate`, and `make seed`. Sign in as `demo@sowline.local` / `sowline-demo`.

1. Open the Sowline Demo workspace. It has one Jira connection named Demo Jira, project key `DEMO`. The stored token is a placeholder, so a live connection test fails on purpose and creates a `jira_connection.failed` notice only if you run the test.
2. Open the Sprint backlog template. Version 1 is published. The Story rule maps the Summary column onto the Jira summary field.
3. Open import history. One dry-run is `succeeded`, with one matched row, summary "Fix login".
4. `GET /api/workspaces/{id}/sla/?window_days=30` shows that dry-run in `dry_run.count`.
5. `GET /api/notification-preferences/` returns every kind enabled. Turn `email_enabled` off and publish or re-seed is not required; the next notice skips email.

Nothing in this seed calls Jira or SMTP.
