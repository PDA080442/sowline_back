"""Dry-run jobs, mapped rows, validation findings and the publish plan."""
import uuid

from django.conf import settings
from django.db import models

from imports.constants import (
    MAX_ERROR_MESSAGE_LENGTH,
    MAX_LOCAL_KEY_LENGTH,
    MAX_SHEET_NAME_LENGTH,
    MAX_STAGE_LENGTH,
    MAX_TRIGGER_LENGTH,
)


class ImportJobKind(models.TextChoices):
    DRY_RUN = "dry_run", "Dry run"
    PUBLISH = "publish", "Publish"


class ImportJobStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    RUNNING = "running", "Running"
    SUCCEEDED = "succeeded", "Succeeded"
    PARTIAL = "partial", "Partial"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


class PublishStrategy(models.TextChoices):
    CREATE = "create", "Create"
    UPDATE = "update", "Update"
    SKIP = "skip", "Skip existing"
    UPSERT = "upsert", "Upsert"
    IGNORE_CONFLICTS = "ignore_conflicts", "Ignore conflicts"


class ImportJobTrigger(models.TextChoices):
    MANUAL = "manual", "Manual"
    SCHEDULE = "schedule", "Schedule"
    SOURCE_UPDATE = "source_update", "Source update"


class ImportJobStage(models.TextChoices):
    QUEUED = "queued", "Queued"
    LOAD = "load", "Load snapshot"
    MAP = "map", "Map rows"
    VALIDATE = "validate", "Validate"
    PLAN = "plan", "Build plan"
    PUBLISH = "publish", "Publish"
    DONE = "done", "Done"


class PlanItemAction(models.TextChoices):
    CREATE = "create", "Create"
    UPDATE = "update", "Update"
    SKIP = "skip", "Skip"


class PlanItemStatus(models.TextChoices):
    PLANNED = "planned", "Planned"
    CREATED = "created", "Created"
    UPDATED = "updated", "Updated"
    SKIPPED = "skipped", "Skipped"
    FAILED = "failed", "Failed"


class ImportJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "tenants.Workspace",
        on_delete=models.CASCADE,
        related_name="import_jobs",
    )
    template = models.ForeignKey(
        "import_templates.ImportTemplate",
        on_delete=models.PROTECT,
        related_name="import_jobs",
    )
    template_version = models.ForeignKey(
        "import_templates.TemplateVersion",
        on_delete=models.PROTECT,
        related_name="import_jobs",
    )
    snapshot = models.ForeignKey(
        "sources.SourceSnapshot",
        on_delete=models.PROTECT,
        related_name="import_jobs",
    )
    kind = models.CharField(max_length=16, choices=ImportJobKind.choices)
    strategy = models.CharField(
        max_length=32,
        choices=PublishStrategy.choices,
        default=PublishStrategy.UPSERT,
    )
    sandbox_project_key = models.CharField(max_length=64, blank=True, default="")
    block_duplicates = models.BooleanField(default=False)
    status = models.CharField(
        max_length=16,
        choices=ImportJobStatus.choices,
        default=ImportJobStatus.QUEUED,
    )
    stage = models.CharField(
        max_length=MAX_STAGE_LENGTH,
        choices=ImportJobStage.choices,
        default=ImportJobStage.QUEUED,
    )
    trigger = models.CharField(
        max_length=MAX_TRIGGER_LENGTH,
        choices=ImportJobTrigger.choices,
        default=ImportJobTrigger.MANUAL,
    )
    progress_current = models.PositiveIntegerField(default=0)
    progress_total = models.PositiveIntegerField(default=0)
    summary = models.JSONField(default=dict, blank=True)
    error_message = models.CharField(max_length=MAX_ERROR_MESSAGE_LENGTH, blank=True, default="")
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="import_jobs",
    )
    celery_task_id = models.CharField(max_length=64, blank=True, default="")
    source_job = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="follow_up_jobs",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["workspace", "status"]),
            models.Index(fields=["template", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.kind} {self.id} ({self.status})"


class ImportRow(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(ImportJob, on_delete=models.CASCADE, related_name="rows")
    sheet_name = models.CharField(max_length=MAX_SHEET_NAME_LENGTH, blank=True, default="")
    row_index = models.PositiveIntegerField()
    source_row = models.JSONField(default=dict, blank=True)
    rule_id = models.UUIDField(null=True, blank=True)
    issue_type_id = models.CharField(max_length=64, blank=True, default="")
    issue_type_name = models.CharField(max_length=255, blank=True, default="")
    local_key = models.CharField(max_length=MAX_LOCAL_KEY_LENGTH, blank=True, default="")
    parent_key = models.CharField(max_length=MAX_LOCAL_KEY_LENGTH, blank=True, default="")
    fields = models.JSONField(default=dict, blank=True)
    matched = models.BooleanField(default=False)

    class Meta:
        ordering = ["row_index", "issue_type_name"]
        indexes = [
            models.Index(fields=["job", "row_index"]),
        ]

    def __str__(self) -> str:
        return f"row {self.row_index} ({self.issue_type_name or 'unmatched'})"


class ImportValidationError(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(ImportJob, on_delete=models.CASCADE, related_name="validation_errors")
    row = models.ForeignKey(
        ImportRow,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="validation_errors",
    )
    severity = models.CharField(max_length=16)
    code = models.CharField(max_length=64)
    field = models.CharField(max_length=255, blank=True, default="")
    message = models.CharField(max_length=MAX_ERROR_MESSAGE_LENGTH)

    class Meta:
        ordering = ["severity", "code"]
        indexes = [
            models.Index(fields=["job", "severity"]),
        ]

    def __str__(self) -> str:
        return f"{self.severity}:{self.code}"


class PublishPlanItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(ImportJob, on_delete=models.CASCADE, related_name="plan_items")
    row = models.ForeignKey(ImportRow, on_delete=models.CASCADE, related_name="plan_items")
    parent_item = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )
    action = models.CharField(max_length=16, choices=PlanItemAction.choices, default=PlanItemAction.CREATE)
    status = models.CharField(max_length=16, choices=PlanItemStatus.choices, default=PlanItemStatus.PLANNED)
    sort_order = models.PositiveIntegerField(default=0)
    depth = models.PositiveIntegerField(default=0)
    local_key = models.CharField(max_length=MAX_LOCAL_KEY_LENGTH, blank=True, default="")
    parent_key = models.CharField(max_length=MAX_LOCAL_KEY_LENGTH, blank=True, default="")
    issue_type_id = models.CharField(max_length=64, blank=True, default="")
    issue_type_name = models.CharField(max_length=255, blank=True, default="")
    fields = models.JSONField(default=dict, blank=True)
    idempotency_key = models.CharField(max_length=64, blank=True, default="")
    jira_issue_key = models.CharField(max_length=64, blank=True, default="")
    jira_issue_id = models.CharField(max_length=64, blank=True, default="")
    attempt_count = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=MAX_ERROR_MESSAGE_LENGTH, blank=True, default="")
    link_status = models.CharField(max_length=16, blank=True, default="")
    link_error = models.CharField(max_length=MAX_ERROR_MESSAGE_LENGTH, blank=True, default="")
    duplicate_keys = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["sort_order"]
        indexes = [
            models.Index(fields=["job", "sort_order"]),
            models.Index(fields=["job", "local_key"]),
        ]

    def __str__(self) -> str:
        return f"{self.action} {self.local_key or self.id}"


class IssueBinding(models.Model):
    """Local idempotency record: one Jira issue per key inside a connection."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "tenants.Workspace",
        on_delete=models.CASCADE,
        related_name="issue_bindings",
    )
    connection = models.ForeignKey(
        "jira.JiraConnection",
        on_delete=models.CASCADE,
        related_name="issue_bindings",
    )
    idempotency_key = models.CharField(max_length=64)
    jira_issue_key = models.CharField(max_length=64)
    jira_issue_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "idempotency_key"],
                name="unique_issue_binding_per_connection",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.idempotency_key} -> {self.jira_issue_key}"


class ScheduleTrigger(models.TextChoices):
    INTERVAL = "interval", "Interval"
    SOURCE_UPDATE = "source_update", "Source update"


class ImportSchedule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenants.Workspace", on_delete=models.CASCADE, related_name="import_schedules")
    template = models.ForeignKey(
        "import_templates.ImportTemplate",
        on_delete=models.CASCADE,
        related_name="import_schedules",
    )
    trigger = models.CharField(max_length=32, choices=ScheduleTrigger.choices)
    interval_minutes = models.PositiveIntegerField(default=60)
    run_publish = models.BooleanField(default=False)
    strategy = models.CharField(max_length=32, default="upsert")
    enabled = models.BooleanField(default=True)
    next_run_at = models.DateTimeField(null=True, blank=True)
    last_job = models.ForeignKey(
        "imports.ImportJob",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_by_schedules",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="import_schedules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.trigger} {self.template_id}"


class PublishWindow(models.Model):
    """When publish may run, and how many Jira calls are allowed per window."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "tenants.Workspace",
        on_delete=models.CASCADE,
        related_name="publish_windows",
    )
    connection = models.ForeignKey(
        "jira.JiraConnection",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="publish_windows",
    )
    timezone = models.CharField(max_length=64, default="UTC")
    days_of_week = models.JSONField(default=list, blank=True)
    start_minute = models.PositiveIntegerField(default=0)
    end_minute = models.PositiveIntegerField(default=24 * 60)
    requests_per_window = models.PositiveIntegerField(default=20)
    window_seconds = models.FloatField(default=1.0)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["workspace", "enabled"]),
        ]

    def __str__(self) -> str:
        return f"window {self.workspace_id}"


class EditLock(models.Model):
    """Short lease so two editors cannot change the same template or job."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenants.Workspace", on_delete=models.CASCADE, related_name="edit_locks")
    target_type = models.CharField(max_length=32)
    target_id = models.UUIDField()
    locked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="edit_locks",
    )
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["target_type", "target_id"],
                name="unique_edit_lock_target",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.target_type}:{self.target_id}"


class DiscussionComment(models.Model):
    """Team note on a template, dry-run, or publish job."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("tenants.Workspace", on_delete=models.CASCADE, related_name="discussion_comments")
    target_type = models.CharField(max_length=32)
    target_id = models.UUIDField()
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="discussion_comments",
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["workspace", "target_type", "target_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.target_type}:{self.target_id}"
