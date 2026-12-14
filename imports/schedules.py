"""Interval and source-triggered import schedules."""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status

from accounts.models import User
from core.exceptions import ApiError
from imports.models import ImportJobTrigger, ImportSchedule, ScheduleTrigger
from imports.services.access import require_editor, require_member
from imports.services.dry_run import start_dry_run
from imports.services.publish import start_publish


def create_schedule(*, workspace_id, user: User, template_id, trigger: str, interval_minutes: int = 60, run_publish: bool = False):
    workspace = require_member(workspace_id=workspace_id, user=user)
    require_editor(user=user, workspace=workspace, action="create_schedule")
    from templates.models import ImportTemplate

    try:
        template = ImportTemplate.objects.get(pk=template_id, workspace=workspace, is_active=True)
    except ImportTemplate.DoesNotExist as exc:
        raise ApiError(detail="Import template not found.", code="NOT_FOUND", status_code=status.HTTP_404_NOT_FOUND) from exc
    next_run = timezone.now() if trigger == ScheduleTrigger.INTERVAL else None
    return ImportSchedule.objects.create(
        workspace=workspace,
        template=template,
        trigger=trigger,
        interval_minutes=max(interval_minutes, 1),
        run_publish=run_publish,
        enabled=True,
        next_run_at=next_run,
        created_by=user,
    )


def list_schedules(*, workspace_id, user: User):
    workspace = require_member(workspace_id=workspace_id, user=user)
    return list(ImportSchedule.objects.filter(workspace=workspace, enabled=True).select_related("template"))


def _run_schedule(schedule: ImportSchedule) -> None:
    user = schedule.created_by
    if user is None:
        return
    job = start_dry_run(
        workspace_id=schedule.workspace_id,
        user=user,
        template_id=schedule.template_id,
        trigger=ImportJobTrigger.SCHEDULE if schedule.trigger == ScheduleTrigger.INTERVAL else ImportJobTrigger.SOURCE_UPDATE,
    )
    schedule.last_job = job
    if schedule.run_publish and job.kind == ImportJobKind.DRY_RUN and job.status == "succeeded":
        publish = start_publish(
            workspace_id=schedule.workspace_id,
            user=user,
            dry_run_job_id=job.id,
            strategy=schedule.strategy,
        )
        schedule.last_job = publish
    if schedule.trigger == ScheduleTrigger.INTERVAL:
        schedule.next_run_at = timezone.now() + timedelta(minutes=schedule.interval_minutes)
    schedule.save(update_fields=["last_job", "next_run_at", "updated_at"])


def run_due_schedules() -> int:
    due = ImportSchedule.objects.filter(
        enabled=True,
        trigger=ScheduleTrigger.INTERVAL,
        next_run_at__lte=timezone.now(),
    ).select_related("template", "created_by")
    count = 0
    for schedule in due:
        _run_schedule(schedule)
        count += 1
    return count


def on_source_refreshed(*, source_type: str, source_id) -> int:
    schedules = ImportSchedule.objects.filter(
        enabled=True,
        trigger=ScheduleTrigger.SOURCE_UPDATE,
        template__source_type=source_type,
        template__source_id=source_id,
    ).select_related("template", "created_by")
    count = 0
    for schedule in schedules:
        _run_schedule(schedule)
        count += 1
    return count
