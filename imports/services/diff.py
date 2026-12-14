"""Estimate what a publish would do and how many Jira calls it would take."""
from imports.models import ImportJob, PlanItemStatus
from imports.services.dry_run import get_job
from imports.services.publish import idempotency_key_for, search_by_fingerprint
from jira.services.crypto import decrypt_secret
from jira.services.jira_client import JiraAuthError, JiraClientError

SECONDS_PER_REQUEST = 0.35


def build_diff(*, workspace_id, job_id, user) -> dict:
    job = get_job(workspace_id=workspace_id, job_id=job_id, user=user)
    connection = job.template.jira_connection
    token = ""
    try:
        token = decrypt_secret(connection.api_token_encrypted)
    except Exception:
        token = ""
    creates = updates = skips = 0
    link_requests = 0
    items = []
    for item in job.plan_items.select_related("parent_item").order_by("sort_order"):
        fingerprint = item.idempotency_key or idempotency_key_for(
            connection_id=connection.id,
            project_key=connection.project_key,
            version_id=job.template_version_id,
            local_key=item.local_key,
        )
        found = item.jira_issue_key
        if not found and item.status == PlanItemStatus.PLANNED and token:
            try:
                found = search_by_fingerprint(
                    base_url=connection.base_url,
                    email=connection.email,
                    api_token=token,
                    project_key=connection.project_key,
                    fingerprint=fingerprint,
                ) or ""
            except (JiraClientError, JiraAuthError):
                found = ""
        if item.status == PlanItemStatus.SKIPPED:
            action = "skip"
            skips += 1
        elif found:
            action = "update"
            updates += 1
        else:
            action = "create"
            creates += 1
        links = 0
        if item.parent_key:
            links += 1
        if str((item.fields or {}).get("sprint") or ""):
            links += 1
        link_requests += links
        items.append(
            {
                "plan_item_id": str(item.id),
                "local_key": item.local_key,
                "action": action,
                "jira_issue_key": found or "",
                "link_requests": links,
            },
        )
    requests = creates + updates + link_requests
    return {
        "job_id": str(job.id),
        "snapshot_id": str(job.snapshot_id),
        "creates": creates,
        "updates": updates,
        "skips": skips,
        "link_requests": link_requests,
        "estimated_requests": requests,
        "estimated_seconds": round(requests * SECONDS_PER_REQUEST, 2),
        "items": items,
    }
