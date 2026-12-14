"""Workspace SLA numbers for dry-run and publish jobs."""
from collections import Counter
from datetime import timedelta

from django.utils import timezone

from core.logging import redact_text
from imports.models import ImportJob, ImportJobKind, ImportJobStatus


def sla_report(*, workspace, window_days: int) -> dict:
    since = timezone.now() - timedelta(days=window_days)
    jobs = list(
        ImportJob.objects.filter(workspace=workspace, created_at__gte=since).select_related("template")[:1000]
    )

    def section(kind: str) -> dict:
        rows = [job for job in jobs if job.kind == kind]
        total = len(rows)
        succeeded = sum(1 for job in rows if job.status == ImportJobStatus.SUCCEEDED)
        failed = sum(1 for job in rows if job.status == ImportJobStatus.FAILED)
        partial = sum(1 for job in rows if job.status == ImportJobStatus.PARTIAL)
        durations = [
            (job.finished_at - job.started_at).total_seconds()
            for job in rows
            if job.started_at and job.finished_at
        ]
        average = round(sum(durations) / len(durations), 2) if durations else None
        rate = round(succeeded / total, 4) if total else None
        return {
            "count": total,
            "succeeded": succeeded,
            "failed": failed,
            "partial": partial,
            "success_rate": rate,
            "avg_duration_seconds": average,
        }

    failed_messages = Counter(
        redact_text(job.error_message)
        for job in jobs
        if job.status == ImportJobStatus.FAILED and job.error_message
    )
    by_template: dict = {}
    for job in jobs:
        if job.status != ImportJobStatus.FAILED:
            continue
        slot = by_template.setdefault(
            job.template_id,
            {
                "template_id": str(job.template_id),
                "template_name": job.template.name,
                "failed": 0,
            },
        )
        slot["failed"] += 1
    problem_templates = sorted(by_template.values(), key=lambda item: item["failed"], reverse=True)[:5]
    return {
        "window_days": window_days,
        "dry_run": section(ImportJobKind.DRY_RUN),
        "publish": section(ImportJobKind.PUBLISH),
        "top_errors": [{"message": message, "count": count} for message, count in failed_messages.most_common(5)],
        "problem_templates": problem_templates,
    }
