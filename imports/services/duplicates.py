"""Find Jira issues that look like the same work without sharing the import fingerprint."""
from imports.services.dry_run import get_job
from jira.services.crypto import decrypt_secret
from jira.services.jira_client import JiraAuthError, JiraClientError
from publishing.services.jira_writer import search_possible_duplicates


def _matches_for_item(*, connection, token: str, project_key: str, item) -> list[dict]:
    summary = str((item.fields or {}).get("summary") or "").strip()
    if not summary or not item.issue_type_id:
        return []
    try:
        matches = search_possible_duplicates(
            base_url=connection.base_url,
            email=connection.email,
            api_token=token,
            project_key=project_key,
            issue_type_id=item.issue_type_id,
            summary=summary,
        )
    except (JiraClientError, JiraAuthError):
        return []
    own = item.jira_issue_key
    return [match for match in matches if match.get("key") and match["key"] != own]


def duplicate_report(*, workspace_id, job_id, user) -> dict:
    job = get_job(workspace_id=workspace_id, job_id=job_id, user=user)
    connection = job.template.jira_connection
    project_key = job.sandbox_project_key or connection.project_key
    try:
        token = decrypt_secret(connection.api_token_encrypted)
    except Exception:
        token = ""
    rows = []
    for item in job.plan_items.order_by("sort_order"):
        matches = _matches_for_item(connection=connection, token=token, project_key=project_key, item=item) if token else []
        if matches:
            item.duplicate_keys = [match["key"] for match in matches]
            item.save(update_fields=["duplicate_keys"])
        rows.append(
            {
                "plan_item_id": str(item.id),
                "local_key": item.local_key,
                "summary": str((item.fields or {}).get("summary") or ""),
                "matches": matches,
            },
        )
    flagged = [row for row in rows if row["matches"]]
    return {
        "job_id": str(job.id),
        "duplicate_count": len(flagged),
        "items": flagged,
    }
