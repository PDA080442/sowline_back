"""Queryable history of dry-run and publish jobs for the run-history screen."""
from imports.models import ImportJob, PublishPlanItem
from imports.services.access import require_member


def import_history(
    *,
    workspace_id,
    user,
    kind: str = "",
    status: str = "",
    template_id=None,
    actor_id=None,
):
    workspace = require_member(workspace_id=workspace_id, user=user)
    qs = ImportJob.objects.filter(workspace=workspace).select_related("template", "template_version", "triggered_by")
    if kind:
        qs = qs.filter(kind=kind)
    if status:
        qs = qs.filter(status=status)
    if template_id:
        qs = qs.filter(template_id=template_id)
    if actor_id:
        qs = qs.filter(triggered_by_id=actor_id)
    jobs = list(qs.order_by("-created_at")[:200])
    keys = {}
    if jobs:
        rows = PublishPlanItem.objects.filter(job__in=jobs).exclude(jira_issue_key="").values_list(
            "job_id",
            "jira_issue_key",
        )
        for job_id, issue_key in rows:
            keys.setdefault(job_id, [])
            if issue_key not in keys[job_id]:
                keys[job_id].append(issue_key)
    return [
        {
            "id": str(job.id),
            "kind": job.kind,
            "status": job.status,
            "stage": job.stage,
            "trigger": job.trigger,
            "strategy": job.strategy,
            "template_id": str(job.template_id),
            "template_name": job.template.name,
            "template_version_id": str(job.template_version_id),
            "version_number": job.template_version.version_number,
            "snapshot_id": str(job.snapshot_id),
            "triggered_by_id": str(job.triggered_by_id) if job.triggered_by_id else None,
            "created_at": job.created_at,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "summary": job.summary or {},
            "issue_keys": keys.get(job.id, []),
            "source_job_id": str(job.source_job_id) if job.source_job_id else None,
        }
        for job in jobs
    ]
