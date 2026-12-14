"""Celery tasks for import dry-run and publish jobs."""
from celery import shared_task

from core.logging import get_logger

logger = get_logger("imports.tasks")


@shared_task(bind=True)
def run_import_job(self, job_id: str) -> None:
    from imports.models import ImportJob, ImportJobKind
    from imports.services.dry_run import execute_dry_run, mark_job_failed
    from imports.services.publish import execute_publish

    logger.info("import_job_task_started", job_id=job_id, task_id=self.request.id)
    try:
        job = ImportJob.objects.get(pk=job_id)
        if job.kind == ImportJobKind.DRY_RUN:
            execute_dry_run(job_id)
        elif job.kind == ImportJobKind.PUBLISH:
            execute_publish(job_id)
        else:
            mark_job_failed(job_id, "Unknown import job kind.")
    except Exception as exc:
        logger.exception("import_job_task_failed", job_id=job_id)
        mark_job_failed(job_id, str(exc))
    logger.info("import_job_task_finished", job_id=job_id, task_id=self.request.id)


@shared_task
def run_due_import_schedules() -> int:
    from imports.schedules import run_due_schedules

    return run_due_schedules()
