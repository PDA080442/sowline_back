"""Publish a dry-run plan to Jira with local idempotency and retry."""
import hashlib
import time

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
    ImportValidationError,
    IssueBinding,
    PlanItemStatus,
    PublishPlanItem,
)
from imports.services.access import require_editor, require_member
from imports.services.dry_run import get_job
from imports.services.duplicates import _matches_for_item
from imports.services.locks import hold_lock
from imports.services.windows import assert_publish_allowed, rate_budget
from sources.services.snapshots import get_active_snapshot
from jira.services.crypto import decrypt_secret
from jira.services.jira_client import JiraAuthError, JiraClientError
from publishing.services.jira_writer import (
    add_issues_to_sprint,
    build_create_payload,
    fetch_my_permissions,
    post_issue,
    put_issue,
    search_by_fingerprint,
)
from publishing.services.rate_limit import acquire as acquire_rate_limit

logger = get_logger("imports.publish")

MAX_ATTEMPTS = 3


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def idempotency_key_for(*, connection_id, project_key: str, version_id, local_key: str) -> str:
    raw = f"{connection_id}:{project_key}:{version_id}:{local_key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, JiraClientError):
        return exc.status_code == 429 or exc.status_code >= 500
    return False


def _budget(connection):
    limit, window = rate_budget(connection)
    acquire_rate_limit(connection_id=str(connection.id), limit=limit, window=window)


def create_with_retry(*, base_url, email, api_token, payload) -> tuple[dict, int]:
    delay = 0.25
    last_error = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            created = post_issue(
                base_url=base_url,
                email=email,
                api_token=api_token,
                payload=payload,
            )
            return created, attempt
        except JiraAuthError:
            raise
        except JiraClientError as exc:
            last_error = exc
            if not _retryable(exc) or attempt == MAX_ATTEMPTS:
                raise
            _sleep(delay)
            delay *= 2
    raise last_error  # pragma: no cover


def start_publish(
    *,
    workspace_id,
    user: User,
    dry_run_job_id,
    strategy: str = "upsert",
    sandbox_project_key: str = "",
    block_duplicates: bool = False,
) -> ImportJob:
    dry_run = get_job(workspace_id=workspace_id, job_id=dry_run_job_id, user=user)
    require_editor(user=user, workspace=dry_run.workspace, action="start_publish")
    assert_publish_allowed(workspace=dry_run.workspace, connection=dry_run.template.jira_connection)
    hold_lock(
        workspace=dry_run.workspace,
        target_type="import_job",
        target_id=dry_run.id,
        user=user,
    )
    if dry_run.kind != ImportJobKind.DRY_RUN or dry_run.status != ImportJobStatus.SUCCEEDED:
        raise ApiError(
            detail="Publish requires a succeeded dry-run job.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    blocking = ImportValidationError.objects.filter(job=dry_run, severity="error").count()
    job = ImportJob.objects.create(
        workspace=dry_run.workspace,
        template=dry_run.template,
        template_version=dry_run.template_version,
        snapshot=dry_run.snapshot,
        kind=ImportJobKind.PUBLISH,
        status=ImportJobStatus.QUEUED,
        stage=ImportJobStage.QUEUED,
        trigger=dry_run.trigger,
        triggered_by=user,
        source_job=dry_run,
        strategy=strategy,
        sandbox_project_key=(sandbox_project_key or "").strip().upper(),
        block_duplicates=block_duplicates,
        summary={"blocked_rows": blocking, "strategy": strategy},
    )
    _copy_plan(dry_run, job)
    active = None
    if dry_run.template.source_type and dry_run.template.source_id:
        active = get_active_snapshot(
            source_type=dry_run.template.source_type,
            source_id=dry_run.template.source_id,
        )
    job.summary = {
        **(job.summary or {}),
        "snapshot_id": str(dry_run.snapshot_id),
        "active_snapshot_id": str(active.id) if active else None,
        "snapshot_drift": bool(active and active.id != dry_run.snapshot_id),
    }
    job.save(update_fields=["summary", "updated_at"])
    log_action(
        action="import_job.publish.requested",
        entity_type="import_job",
        entity_id=str(job.id),
        actor=user,
        payload={"dry_run_job_id": str(dry_run.id)},
    )
    from imports.tasks import run_import_job

    async_result = run_import_job.delay(str(job.id))
    job.celery_task_id = getattr(async_result, "id", "") or ""
    job.save(update_fields=["celery_task_id", "updated_at"])
    job.refresh_from_db()
    return job


def _copy_plan(dry_run: ImportJob, job: ImportJob) -> None:
    error_row_ids = set(
        ImportValidationError.objects.filter(job=dry_run, severity="error").values_list("row_id", flat=True),
    )
    connection = dry_run.template.jira_connection
    project_key = job.sandbox_project_key or connection.project_key
    id_map = {}
    for item in dry_run.plan_items.select_related("row").order_by("sort_order"):
        blocked = item.row_id in error_row_ids
        key = idempotency_key_for(
            connection_id=connection.id,
            project_key=project_key,
            version_id=dry_run.template_version_id,
            local_key=item.local_key,
        )
        clone = PublishPlanItem.objects.create(
            job=job,
            row=item.row,
            action=item.action,
            status=PlanItemStatus.SKIPPED if blocked else PlanItemStatus.PLANNED,
            sort_order=item.sort_order,
            depth=item.depth,
            local_key=item.local_key,
            parent_key=item.parent_key,
            issue_type_id=item.issue_type_id,
            issue_type_name=item.issue_type_name,
            fields=item.fields,
            idempotency_key=key,
            last_error="Row has validation errors." if blocked else "",
        )
        id_map[item.id] = clone
    for item in dry_run.plan_items.exclude(parent_item=None):
        clone = id_map[item.id]
        parent = id_map.get(item.parent_item_id)
        if parent:
            clone.parent_item = parent
            clone.save(update_fields=["parent_item"])


def start_rerun(*, workspace_id, user: User, job_id, failed_only: bool = False, plan_item_ids=None) -> ImportJob:
    source = get_job(workspace_id=workspace_id, job_id=job_id, user=user)
    require_editor(user=user, workspace=source.workspace, action="rerun_publish")
    if source.kind != ImportJobKind.PUBLISH:
        raise ApiError(
            detail="Only a publish job can be rerun.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    selected = source.plan_items.all()
    if plan_item_ids:
        selected = selected.filter(pk__in=list(plan_item_ids))
    elif failed_only:
        selected = selected.filter(status=PlanItemStatus.FAILED)
    else:
        raise ApiError(
            detail="Pass failed_only or plan_item_ids.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    selected = list(selected.order_by("sort_order"))
    if not selected:
        raise ApiError(
            detail="Nothing to rerun.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    job = ImportJob.objects.create(
        workspace=source.workspace,
        template=source.template,
        template_version=source.template_version,
        snapshot=source.snapshot,
        kind=ImportJobKind.PUBLISH,
        status=ImportJobStatus.QUEUED,
        strategy=source.strategy,
        sandbox_project_key=source.sandbox_project_key,
        triggered_by=user,
        source_job=source,
        summary={"rerun_of": str(source.id), "items": len(selected)},
    )
    id_map = {}
    for item in selected:
        clone = PublishPlanItem.objects.create(
            job=job,
            row=item.row,
            action=item.action,
            status=PlanItemStatus.PLANNED,
            sort_order=item.sort_order,
            depth=item.depth,
            local_key=item.local_key,
            parent_key=item.parent_key,
            issue_type_id=item.issue_type_id,
            issue_type_name=item.issue_type_name,
            fields=item.fields,
            idempotency_key=item.idempotency_key,
        )
        id_map[item.id] = clone
    for item in selected:
        if item.parent_item_id and item.parent_item_id in id_map:
            clone = id_map[item.id]
            clone.parent_item = id_map[item.parent_item_id]
            clone.save(update_fields=["parent_item"])
    from imports.tasks import run_import_job

    run_import_job.delay(str(job.id))
    job.refresh_from_db()
    return job


def _notify_terminal(job: ImportJob, *, critical: bool) -> None:
    from notifications.services import notify_job

    notify_job(
        job,
        kind="import_job.finished",
        title=f"Publish {job.status}",
        body=f"Publish job finished with status {job.status}.",
    )
    if critical:
        notify_job(
            job,
            kind="critical.failure",
            title="Publish failed",
            body="Publish job failed.",
        )


def execute_publish(job_id: str) -> None:
    job = ImportJob.objects.select_related(
        "template__jira_connection",
        "template_version",
        "snapshot",
    ).get(pk=job_id)
    if job.status in {ImportJobStatus.CANCELLED, ImportJobStatus.SUCCEEDED}:
        return
    connection = job.template.jira_connection
    token = decrypt_secret(connection.api_token_encrypted)
    project_key = job.sandbox_project_key or connection.project_key
    permissions = fetch_my_permissions(
        base_url=connection.base_url,
        email=connection.email,
        api_token=token,
        project_key=project_key,
    )
    if not permissions.get("CREATE_ISSUES"):
        job.status = ImportJobStatus.FAILED
        job.error_message = "Jira user cannot create issues in this project."
        job.finished_at = timezone.now()
        job.summary = {"created": 0, "failed": 0, "skipped": 0, "permission": "CREATE_ISSUES"}
        job.save(update_fields=["status", "error_message", "finished_at", "summary", "updated_at"])
        _notify_terminal(job, critical=True)
        return
    items = list(job.plan_items.order_by("sort_order"))
    for item in items:
        if item.status != PlanItemStatus.PLANNED:
            continue
        summary = str((item.fields or {}).get("summary") or "").strip()
        if not summary:
            item.status = PlanItemStatus.SKIPPED
            item.last_error = "Required field summary is empty."
            item.save(update_fields=["status", "last_error"])
    job.status = ImportJobStatus.RUNNING
    job.stage = ImportJobStage.PUBLISH
    job.started_at = timezone.now()
    job.progress_total = len(items)
    job.progress_current = 0
    job.save(update_fields=["status", "stage", "started_at", "progress_total", "progress_current", "updated_at"])

    created = 0
    failed = 0
    skipped = 0
    reused = 0
    for index, item in enumerate(items, start=1):
        job.refresh_from_db(fields=["status"])
        if job.status == ImportJobStatus.CANCELLED:
            return
        if item.status == PlanItemStatus.SKIPPED:
            skipped += 1
            job.progress_current = index
            job.save(update_fields=["progress_current", "updated_at"])
            continue
        binding = IssueBinding.objects.filter(
            connection=connection,
            idempotency_key=item.idempotency_key,
        ).first()
        if binding:
            item.jira_issue_key = binding.jira_issue_key
            item.jira_issue_id = binding.jira_issue_id
            item.status = PlanItemStatus.CREATED
            item.attempt_count = 0
            item.save(update_fields=["jira_issue_key", "jira_issue_id", "status", "attempt_count"])
            reused += 1
            created += 1
        else:
            payload = build_create_payload(
                project_key=project_key,
                issue_type_id=item.issue_type_id,
                fields=item.fields or {},
            )
            duplicates = _matches_for_item(
                connection=connection,
                token=token,
                project_key=project_key,
                item=item,
            )
            if duplicates:
                item.duplicate_keys = [match["key"] for match in duplicates]
                item.save(update_fields=["duplicate_keys"])
                if job.block_duplicates:
                    item.status = PlanItemStatus.SKIPPED
                    item.last_error = "Possible duplicate: " + ", ".join(item.duplicate_keys)
                    item.save(update_fields=["status", "last_error", "duplicate_keys"])
                    skipped += 1
                    job.progress_current = index
                    job.save(update_fields=["progress_current", "updated_at"])
                    continue
            label = f"sowline-{item.idempotency_key[:16]}"
            labels = payload["fields"].get("labels")
            if isinstance(labels, list):
                if label not in labels:
                    labels.append(label)
            else:
                payload["fields"]["labels"] = [label]
            try:
                _budget(connection)
                found = search_by_fingerprint(
                    base_url=connection.base_url,
                    email=connection.email,
                    api_token=token,
                    project_key=project_key,
                    fingerprint=item.idempotency_key,
                )
            except (JiraClientError, JiraAuthError) as exc:
                item.status = PlanItemStatus.FAILED
                item.last_error = str(exc)[:2000]
                item.save(update_fields=["status", "last_error"])
                failed += 1
                job.progress_current = index
                job.save(update_fields=["progress_current", "updated_at"])
                continue
            strategy = job.strategy or "upsert"
            if found and strategy in {"create", "skip", "ignore_conflicts"}:
                item.status = PlanItemStatus.SKIPPED
                item.jira_issue_key = found
                item.last_error = "Existing issue left unchanged by the publish strategy."
                item.save(update_fields=["status", "jira_issue_key", "last_error"])
                skipped += 1
                job.progress_current = index
                job.save(update_fields=["progress_current", "updated_at"])
                continue
            if not found and strategy == "update":
                item.status = PlanItemStatus.FAILED
                item.last_error = "No existing Jira issue matches this fingerprint."
                item.save(update_fields=["status", "last_error"])
                failed += 1
                job.progress_current = index
                job.save(update_fields=["progress_current", "updated_at"])
                continue
            if found:
                try:
                    _budget(connection)
                    call_with_retry(
                        lambda issue_key=found, body=payload: put_issue(
                            base_url=connection.base_url,
                            email=connection.email,
                            api_token=token,
                            issue_key=issue_key,
                            fields=body["fields"],
                        ),
                    )
                except (JiraClientError, JiraAuthError) as exc:
                    item.status = PlanItemStatus.FAILED
                    item.last_error = str(exc)[:2000]
                    item.save(update_fields=["status", "last_error"])
                    failed += 1
                else:
                    IssueBinding.objects.get_or_create(
                        connection=connection,
                        idempotency_key=item.idempotency_key,
                        defaults={
                            "workspace": job.workspace,
                            "jira_issue_key": found,
                            "jira_issue_id": "",
                        },
                    )
                    item.jira_issue_key = found
                    item.status = PlanItemStatus.UPDATED
                    item.attempt_count = 1
                    item.save(update_fields=["jira_issue_key", "status", "attempt_count", "last_error"])
                    created += 1
                job.progress_current = index
                job.save(update_fields=["progress_current", "updated_at"])
                continue
            try:
                _budget(connection)
                result, attempts = create_with_retry(
                    base_url=connection.base_url,
                    email=connection.email,
                    api_token=token,
                    payload=payload,
                )
            except (JiraClientError, JiraAuthError) as exc:
                if getattr(exc, "status_code", None) == 409 and strategy == "ignore_conflicts":
                    item.status = PlanItemStatus.SKIPPED
                    item.last_error = "Conflict ignored."
                    item.save(update_fields=["status", "last_error"])
                    skipped += 1
                else:
                    item.status = PlanItemStatus.FAILED
                    item.attempt_count = MAX_ATTEMPTS if _retryable(exc) else 1
                    item.last_error = str(exc)[:2000]
                    item.save(update_fields=["status", "attempt_count", "last_error"])
                    failed += 1
            else:
                with transaction.atomic():
                    IssueBinding.objects.create(
                        workspace=job.workspace,
                        connection=connection,
                        idempotency_key=item.idempotency_key,
                        jira_issue_key=result["key"],
                        jira_issue_id=result["id"],
                    )
                    item.jira_issue_key = result["key"]
                    item.jira_issue_id = result["id"]
                    item.status = PlanItemStatus.CREATED
                    item.attempt_count = attempts
                    item.last_error = ""
                    item.save(
                        update_fields=[
                            "jira_issue_key",
                            "jira_issue_id",
                            "status",
                            "attempt_count",
                            "last_error",
                        ],
                    )
                created += 1
        job.progress_current = index
        job.save(update_fields=["progress_current", "updated_at"])

    if failed and created:
        final = ImportJobStatus.PARTIAL
    elif failed and not created:
        final = ImportJobStatus.FAILED
    else:
        final = ImportJobStatus.SUCCEEDED
    job.status = final
    job.stage = ImportJobStage.DONE
    job.finished_at = timezone.now()
    job.summary = {
        **(job.summary or {}),
        "created": created,
        "failed": failed,
        "skipped": skipped,
        "reused": reused,
        "requests_planned": len(items) - skipped,
        "sandbox_project_key": project_key if job.sandbox_project_key else "",
    }
    job.save(update_fields=["status", "stage", "finished_at", "summary", "updated_at"])
    _apply_links(job, connection, token)
    logger.info("publish_finished", job_id=str(job.id), status=final, **job.summary)
    _notify_terminal(job, critical=final == ImportJobStatus.FAILED)


def _apply_links(job: ImportJob, connection, token: str) -> None:
    """Parents are already created (plan is ordered). Then parent, epic and sprint links."""
    items = list(job.plan_items.select_related("parent_item").order_by("sort_order"))
    for item in items:
        if item.status != PlanItemStatus.CREATED or not item.jira_issue_key:
            continue
        fields = {}
        parent = item.parent_item
        if parent and parent.jira_issue_key:
            fields["parent"] = {"key": parent.jira_issue_key}
            if (parent.issue_type_name or "").lower() == "epic":
                fields["epic"] = {"key": parent.jira_issue_key}
        sprint_id = str((item.fields or {}).get("sprint") or "")
        try:
            if fields:
                _budget(connection)
                call_with_retry(
                    lambda: put_issue(
                        base_url=connection.base_url,
                        email=connection.email,
                        api_token=token,
                        issue_key=item.jira_issue_key,
                        fields=fields,
                    ),
                )
            if sprint_id:
                _budget(connection)
                call_with_retry(
                    lambda: add_issues_to_sprint(
                        base_url=connection.base_url,
                        email=connection.email,
                        api_token=token,
                        sprint_id=sprint_id,
                        issue_keys=[item.jira_issue_key],
                    ),
                )
        except (JiraClientError, JiraAuthError) as exc:
            item.link_status = "failed"
            item.link_error = str(exc)[:2000]
        else:
            item.link_status = "linked" if (fields or sprint_id) else "not_needed"
            item.link_error = ""
        item.save(update_fields=["link_status", "link_error"])


def call_with_retry(operation):
    delay = 0.25
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return operation()
        except JiraAuthError:
            raise
        except JiraClientError as exc:
            if not _retryable(exc) or attempt == MAX_ATTEMPTS:
                raise
            _sleep(delay)
            delay *= 2
    return None
