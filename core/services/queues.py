"""Celery queue depth plus stuck and failed import jobs for one workspace."""
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from core.logging import get_logger, redact_text
from imports.models import ImportJob, ImportJobStatus

logger = get_logger("core.queues")

STUCK_AFTER = timedelta(minutes=15)


def inspect_queues() -> list[dict]:
    """Broker inspect. Eager tests never open a Redis connection."""
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        return [
            {
                "name": "celery",
                "depth": 0,
                "active": 0,
                "reserved": 0,
                "workers": 0,
                "detail": "eager",
            }
        ]
    try:
        from config.celery import app

        timeout = getattr(settings, "CELERY_INSPECT_TIMEOUT", 0.5)
        inspector = app.control.inspect(timeout=timeout)
        active = inspector.active() or {}
        reserved = inspector.reserved() or {}
        active_count = sum(len(tasks or []) for tasks in active.values())
        reserved_count = sum(len(tasks or []) for tasks in reserved.values())
        return [
            {
                "name": "celery",
                "depth": reserved_count,
                "active": active_count,
                "reserved": reserved_count,
                "workers": len(active),
                "detail": "ok",
            }
        ]
    except Exception as exc:
        logger.warning("celery_inspect_unavailable", error=redact_text(str(exc)))
        return [
            {
                "name": "celery",
                "depth": None,
                "active": None,
                "reserved": None,
                "workers": 0,
                "detail": "inspect_unavailable",
            }
        ]


def _job_payload(job: ImportJob) -> dict:
    return {
        "job_id": str(job.id),
        "kind": job.kind,
        "status": job.status,
        "stage": job.stage,
        "error_message": redact_text(job.error_message or ""),
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "created_at": job.created_at,
    }


def queue_report(*, workspace) -> dict:
    now = timezone.now()
    stuck_before = now - STUCK_AFTER
    stuck = (
        ImportJob.objects.filter(workspace=workspace)
        .filter(
            Q(status=ImportJobStatus.RUNNING, started_at__lt=stuck_before)
            | Q(status=ImportJobStatus.QUEUED, created_at__lt=stuck_before)
        )
        .order_by("created_at")[:20]
    )
    failed = ImportJob.objects.filter(workspace=workspace, status=ImportJobStatus.FAILED).order_by("-finished_at")[:20]
    return {
        "queues": inspect_queues(),
        "stuck_jobs": [_job_payload(job) for job in stuck],
        "failed_jobs": [_job_payload(job) for job in failed],
    }
