"""Build a publish plan from a template version and a frozen source snapshot."""
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts.models import User
from audit.services.log_action import log_action
from core.exceptions import ApiError
from core.logging import get_logger
from imports.models import (
    ImportJob,
    ImportJobKind,
    ImportJobStage,
    ImportJobStatus,
    ImportJobTrigger,
    ImportRow,
    ImportValidationError,
    PlanItemAction,
    PlanItemStatus,
    PublishPlanItem,
)
from imports.services.access import require_editor, require_member
from imports.services.rows import snapshot_rows
from sources.models import SourceSnapshot
from sources.services.snapshots import get_active_snapshot
from templates.models import ImportTemplate, TemplateVersion, TemplateVersionStatus
from templates.services.preview import preview_row
from templates.services.validation import validate_template_version

logger = get_logger("imports.dry_run")


def _get_template(*, workspace, template_id) -> ImportTemplate:
    try:
        return ImportTemplate.objects.select_related("jira_connection", "published_version").get(
            pk=template_id,
            workspace=workspace,
            is_active=True,
        )
    except ImportTemplate.DoesNotExist as exc:
        raise ApiError(
            detail="Import template not found.",
            code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc


def _resolve_version(template: ImportTemplate, version_id) -> TemplateVersion:
    if version_id is None:
        if template.published_version_id is None:
            raise ApiError(
                detail="Template has no published version. Pass version_id to dry-run a draft.",
                code="VALIDATION_ERROR",
                field_errors={"version_id": ["Published version is missing."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return template.published_version
    try:
        return template.versions.get(pk=version_id)
    except TemplateVersion.DoesNotExist as exc:
        raise ApiError(
            detail="Template version not found.",
            code="VALIDATION_ERROR",
            field_errors={"version_id": ["Template version not found."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


def _resolve_snapshot(*, workspace, template: ImportTemplate, snapshot_id) -> SourceSnapshot:
    if snapshot_id is not None:
        try:
            snapshot = SourceSnapshot.objects.get(pk=snapshot_id, workspace=workspace)
        except SourceSnapshot.DoesNotExist as exc:
            raise ApiError(
                detail="Source snapshot not found.",
                code="VALIDATION_ERROR",
                field_errors={"snapshot_id": ["Source snapshot not found in this workspace."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc
    else:
        if not template.source_type or not template.source_id:
            raise ApiError(
                detail="Template has no source. Pass snapshot_id.",
                code="NO_SNAPSHOT",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        snapshot = get_active_snapshot(source_type=template.source_type, source_id=template.source_id)
        if snapshot is None or snapshot.workspace_id != workspace.id:
            raise ApiError(
                detail="The source has no active snapshot. Refresh it or pass snapshot_id.",
                code="NO_SNAPSHOT",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    if template.source_id and snapshot.source_id != template.source_id:
        raise ApiError(
            detail="Snapshot does not belong to the template source.",
            code="VALIDATION_ERROR",
            field_errors={"snapshot_id": ["Snapshot does not belong to the template source."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return snapshot


def start_dry_run(
    *,
    workspace_id,
    user: User,
    template_id,
    version_id=None,
    snapshot_id=None,
    trigger: str = ImportJobTrigger.MANUAL,
) -> ImportJob:
    workspace = require_member(workspace_id=workspace_id, user=user)
    require_editor(user=user, workspace=workspace, action="start_dry_run")
    template = _get_template(workspace=workspace, template_id=template_id)
    version = _resolve_version(template, version_id)
    if version.status == TemplateVersionStatus.ARCHIVED:
        raise ApiError(
            detail="Archived versions cannot be dry-run.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    report = validate_template_version(version=version)
    if not report["dry_run_allowed"]:
        raise ApiError(
            detail="Template version failed validation.",
            code="TEMPLATE_INVALID",
            field_errors={"rules": [item["message"] for item in report["issues"] if item["severity"] == "error"]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    snapshot = _resolve_snapshot(workspace=workspace, template=template, snapshot_id=snapshot_id)
    job = ImportJob.objects.create(
        workspace=workspace,
        template=template,
        template_version=version,
        snapshot=snapshot,
        kind=ImportJobKind.DRY_RUN,
        status=ImportJobStatus.QUEUED,
        stage=ImportJobStage.QUEUED,
        trigger=trigger,
        triggered_by=user,
    )
    log_action(
        action="import_job.dry_run.requested",
        entity_type="import_job",
        entity_id=str(job.id),
        actor=user,
        payload={
            "template_id": str(template.id),
            "version_id": str(version.id),
            "snapshot_id": str(snapshot.id),
        },
    )
    from imports.tasks import run_import_job

    async_result = run_import_job.delay(str(job.id))
    job.celery_task_id = getattr(async_result, "id", "") or ""
    job.save(update_fields=["celery_task_id", "updated_at"])
    job.refresh_from_db()
    logger.info("dry_run_queued", job_id=str(job.id), template_id=str(template.id))
    return job


def get_job(*, workspace_id, job_id, user: User) -> ImportJob:
    workspace = require_member(workspace_id=workspace_id, user=user)
    try:
        return ImportJob.objects.select_related("template", "template_version", "snapshot").get(
            pk=job_id,
            workspace=workspace,
        )
    except ImportJob.DoesNotExist as exc:
        raise ApiError(
            detail="Import job not found.",
            code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc


def cancel_job(*, workspace_id, job_id, user: User) -> ImportJob:
    job = get_job(workspace_id=workspace_id, job_id=job_id, user=user)
    require_editor(user=user, workspace=job.workspace, action="cancel_job")
    if job.status not in {ImportJobStatus.QUEUED, ImportJobStatus.RUNNING}:
        raise ApiError(
            detail="Only a queued or running job can be cancelled.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    job.status = ImportJobStatus.CANCELLED
    job.error_message = "Cancelled."
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "error_message", "finished_at", "updated_at"])
    log_action(
        action="import_job.cancel",
        entity_type="import_job",
        entity_id=str(job.id),
        actor=user,
        payload={"previous_stage": job.stage},
    )
    return job


def list_jobs(*, workspace_id, user: User, template_id=None):
    workspace = require_member(workspace_id=workspace_id, user=user)
    qs = ImportJob.objects.filter(workspace=workspace).select_related("template", "template_version")
    if template_id:
        qs = qs.filter(template_id=template_id)
    return list(qs.order_by("-created_at"))


def _set_stage(job: ImportJob, stage: str, current: int | None = None) -> None:
    job.stage = stage
    fields = ["stage", "updated_at"]
    if current is not None:
        job.progress_current = current
        fields.append("progress_current")
    job.save(update_fields=fields)


def _cancelled(job: ImportJob) -> bool:
    job.refresh_from_db(fields=["status"])
    return job.status == ImportJobStatus.CANCELLED


@transaction.atomic
def _persist_plan(job: ImportJob, built_rows: list[dict], findings: list[dict]) -> None:
    row_models = []
    for item in built_rows:
        row_models.append(
            ImportRow(
                job=job,
                sheet_name=item["sheet_name"],
                row_index=item["row_index"],
                source_row=item["source_row"],
                rule_id=item.get("rule_id"),
                issue_type_id=item.get("issue_type_id") or "",
                issue_type_name=item.get("issue_type_name") or "",
                local_key=item.get("local_key") or "",
                parent_key=item.get("parent_key") or "",
                fields=item.get("fields") or {},
                matched=item["matched"],
            ),
        )
    ImportRow.objects.bulk_create(row_models)
    saved = {(row.row_index, str(row.rule_id) if row.rule_id else ""): row for row in job.rows.all()}
    error_models = []
    for finding in findings:
        row = None
        if finding.get("row_index") is not None:
            row = saved.get((finding["row_index"], finding.get("rule_key") or ""))
        error_models.append(
            ImportValidationError(
                job=job,
                row=row,
                severity=finding["severity"],
                code=finding["code"],
                field=finding.get("field") or "",
                message=finding["message"][:2000],
            ),
        )
    if error_models:
        ImportValidationError.objects.bulk_create(error_models)

    plan_by_key: dict[str, PublishPlanItem] = {}
    ordered = [item for item in built_rows if item["matched"]]
    ordered.sort(key=lambda item: (item["depth"], item["rule_position"], item["row_index"]))
    for sort_order, item in enumerate(ordered):
        row = saved[(item["row_index"], str(item["rule_id"]))]
        plan = PublishPlanItem.objects.create(
            job=job,
            row=row,
            action=PlanItemAction.CREATE,
            status=PlanItemStatus.PLANNED,
            sort_order=sort_order,
            depth=item["depth"],
            local_key=item["local_key"],
            parent_key=item["parent_key"],
            issue_type_id=item["issue_type_id"],
            issue_type_name=item["issue_type_name"],
            fields=item["fields"],
        )
        if item["local_key"]:
            plan_by_key[item["local_key"]] = plan
    for plan in PublishPlanItem.objects.filter(job=job).exclude(parent_key=""):
        parent = plan_by_key.get(plan.parent_key)
        if parent and parent.id != plan.id:
            plan.parent_item = parent
            plan.save(update_fields=["parent_item"])


def execute_dry_run(job_id: str) -> None:
    job = ImportJob.objects.select_related("template", "template_version", "snapshot", "triggered_by").get(pk=job_id)
    if job.status in {ImportJobStatus.CANCELLED, ImportJobStatus.SUCCEEDED}:
        return
    if job.kind != ImportJobKind.DRY_RUN:
        return
    user = job.triggered_by
    job.status = ImportJobStatus.RUNNING
    job.started_at = timezone.now()
    job.stage = ImportJobStage.LOAD
    job.save(update_fields=["status", "started_at", "stage", "updated_at"])
    if _cancelled(job):
        return

    version = job.template_version
    rows = snapshot_rows(job.snapshot)
    job.progress_total = len(rows)
    job.save(update_fields=["progress_total", "updated_at"])
    _set_stage(job, ImportJobStage.MAP, 0)

    rules = list(version.rules.select_related("parent_rule").order_by("position"))
    depth_by_rule = {}
    for rule in rules:
        depth = 0
        cursor = rule
        seen = set()
        while cursor.parent_rule_id and cursor.parent_rule_id not in seen:
            seen.add(cursor.id)
            depth += 1
            cursor = cursor.parent_rule
        depth_by_rule[rule.id] = depth
    position_by_rule = {rule.id: rule.position for rule in rules}

    built = []
    findings = []
    for report_issue in validate_template_version(version=version)["issues"]:
        if report_issue["severity"] == "warning":
            findings.append(
                {
                    "severity": "warning",
                    "code": report_issue["code"],
                    "field": report_issue.get("field") or "",
                    "message": report_issue["message"],
                    "row_index": None,
                },
            )

    for offset, source in enumerate(rows):
        if _cancelled(job):
            return
        preview = preview_row(version=version, user=user, row=source["values"])
        if not preview["matched"]:
            built.append(
                {
                    "sheet_name": source["sheet_name"],
                    "row_index": source["row_index"],
                    "source_row": source["values"],
                    "matched": False,
                    "local_key": "",
                    "parent_key": "",
                    "fields": {},
                    "depth": 0,
                    "rule_position": 0,
                },
            )
            findings.append(
                {
                    "severity": "warning",
                    "code": "UNMATCHED_ROW",
                    "field": "",
                    "message": "Row did not match any template rule.",
                    "row_index": source["row_index"],
                    "rule_key": "",
                },
            )
        for matched in preview["rules"]:
            rule_id = matched["rule_id"]
            values = source["values"]
            key_column = ""
            for rule in rules:
                if str(rule.id) == str(rule_id):
                    key_column = rule.key_column
                    break
            local_key = str(values.get(key_column) or "") if key_column else ""
            if not local_key:
                local_key = f"{source['sheet_name']}:{source['row_index']}:{rule_id}"
            fields = {item["jira_field_key"]: item["value"] for item in matched["fields"]}
            built.append(
                {
                    "sheet_name": source["sheet_name"],
                    "row_index": source["row_index"],
                    "source_row": values,
                    "matched": True,
                    "rule_id": rule_id,
                    "issue_type_id": matched["issue_type_id"],
                    "issue_type_name": matched["issue_type_name"],
                    "local_key": local_key[:255],
                    "parent_key": (matched.get("parent_key") or "")[:255],
                    "fields": fields,
                    "depth": depth_by_rule.get(_uuid(rule_id), 0),
                    "rule_position": position_by_rule.get(_uuid(rule_id), 0),
                },
            )
            for error in matched["errors"]:
                findings.append(
                    {
                        "severity": "error",
                        "code": error["code"],
                        "field": error.get("field") or "",
                        "message": error["message"],
                        "row_index": source["row_index"],
                        "rule_key": str(rule_id),
                    },
                )
        _set_stage(job, ImportJobStage.MAP, offset + 1)

    _set_stage(job, ImportJobStage.VALIDATE)
    _set_stage(job, ImportJobStage.PLAN)
    _persist_plan(job, built, findings)
    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    job.summary = {
        "rows": len(rows),
        "matched_rows": len({item["row_index"] for item in built if item["matched"]}),
        "plan_items": sum(1 for item in built if item["matched"]),
        "errors": error_count,
        "warnings": warning_count,
    }
    job.status = ImportJobStatus.SUCCEEDED
    job.stage = ImportJobStage.DONE
    job.progress_current = len(rows)
    job.finished_at = timezone.now()
    job.save(
        update_fields=["summary", "status", "stage", "progress_current", "finished_at", "updated_at"],
    )
    logger.info("dry_run_finished", job_id=str(job.id), **job.summary)
    from notifications.services import notify_job

    notify_job(
        job,
        kind="import_job.dry_run.finished",
        title=f"Dry-run {job.status}",
        body=f"Dry-run finished with status {job.status}.",
    )


def _uuid(value):
    import uuid

    if isinstance(value, uuid.UUID):
        return value
    return uuid.UUID(str(value))


def mark_job_failed(job_id: str, message: str) -> None:
    updated = ImportJob.objects.filter(pk=job_id).exclude(status=ImportJobStatus.CANCELLED).update(
        status=ImportJobStatus.FAILED,
        error_message=message[:2000],
        finished_at=timezone.now(),
    )
    if not updated:
        return
    job = ImportJob.objects.select_related("triggered_by", "workspace").filter(pk=job_id).first()
    if job is None:
        return
    from notifications.services import notify_job

    notify_job(
        job,
        kind="critical.failure",
        title=f"Import {job.kind} failed",
        body="Import job failed.",
    )
