"""Serializers for import jobs, rows, errors and the publish plan."""
from rest_framework import serializers

from imports.models import ImportJob, ImportJobKind, ImportRow, ImportValidationError, PublishPlanItem


class PublishDiffItemSerializer(serializers.Serializer):
    plan_item_id = serializers.UUIDField()
    local_key = serializers.CharField(allow_blank=True)
    action = serializers.CharField()
    jira_issue_key = serializers.CharField(allow_blank=True)
    link_requests = serializers.IntegerField()


class PublishDiffSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    snapshot_id = serializers.UUIDField()
    creates = serializers.IntegerField()
    updates = serializers.IntegerField()
    skips = serializers.IntegerField()
    link_requests = serializers.IntegerField()
    estimated_requests = serializers.IntegerField()
    estimated_seconds = serializers.FloatField()
    items = PublishDiffItemSerializer(many=True)


class ImportScheduleSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    template_id = serializers.UUIDField()
    trigger = serializers.CharField()
    interval_minutes = serializers.IntegerField()
    run_publish = serializers.BooleanField()
    strategy = serializers.CharField()
    enabled = serializers.BooleanField()
    next_run_at = serializers.DateTimeField(allow_null=True)

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "template_id": str(instance.template_id),
            "trigger": instance.trigger,
            "interval_minutes": instance.interval_minutes,
            "run_publish": instance.run_publish,
            "strategy": instance.strategy,
            "enabled": instance.enabled,
            "next_run_at": instance.next_run_at,
        }


class ImportScheduleCreateSerializer(serializers.Serializer):
    template_id = serializers.UUIDField()
    trigger = serializers.ChoiceField(choices=["interval", "source_update"])
    interval_minutes = serializers.IntegerField(required=False, min_value=1, default=60)
    run_publish = serializers.BooleanField(required=False, default=False)


class RerunRequestSerializer(serializers.Serializer):
    failed_only = serializers.BooleanField(required=False, default=False)
    plan_item_ids = serializers.ListField(child=serializers.UUIDField(), required=False)


class PublishWindowSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    connection_id = serializers.UUIDField(allow_null=True, required=False)
    timezone = serializers.CharField(required=False, default="UTC")
    days_of_week = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), required=False)
    start_minute = serializers.IntegerField(min_value=0, max_value=1440, required=False, default=0)
    end_minute = serializers.IntegerField(min_value=0, max_value=1440, required=False, default=1440)
    requests_per_window = serializers.IntegerField(min_value=1, required=False, default=20)
    window_seconds = serializers.FloatField(min_value=0.1, required=False, default=1.0)
    enabled = serializers.BooleanField(required=False, default=True)

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "connection_id": str(instance.connection_id) if instance.connection_id else None,
            "timezone": instance.timezone,
            "days_of_week": instance.days_of_week,
            "start_minute": instance.start_minute,
            "end_minute": instance.end_minute,
            "requests_per_window": instance.requests_per_window,
            "window_seconds": instance.window_seconds,
            "enabled": instance.enabled,
        }


class PublishRequestSerializer(serializers.Serializer):
    strategy = serializers.ChoiceField(
        choices=["create", "update", "skip", "upsert", "ignore_conflicts"],
        required=False,
        default="upsert",
    )
    sandbox_project_key = serializers.CharField(required=False, allow_blank=True, default="")
    block_duplicates = serializers.BooleanField(required=False, default=False)


class ImportJobCreateSerializer(serializers.Serializer):
    template_id = serializers.UUIDField()
    version_id = serializers.UUIDField(required=False, allow_null=True)
    snapshot_id = serializers.UUIDField(required=False, allow_null=True)
    kind = serializers.ChoiceField(choices=ImportJobKind.choices, default=ImportJobKind.DRY_RUN)

    def validate_kind(self, value: str) -> str:
        if value != ImportJobKind.DRY_RUN:
            raise serializers.ValidationError("Only dry_run can be started on this endpoint.")
        return value


class ImportJobSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    workspace_id = serializers.UUIDField()
    template_id = serializers.UUIDField()
    template_version_id = serializers.UUIDField()
    snapshot_id = serializers.UUIDField()
    kind = serializers.CharField()
    status = serializers.CharField()
    stage = serializers.CharField()
    trigger = serializers.CharField()
    progress_current = serializers.IntegerField()
    progress_total = serializers.IntegerField()
    summary = serializers.JSONField()
    error_message = serializers.CharField()
    triggered_by_id = serializers.UUIDField(allow_null=True)
    started_at = serializers.DateTimeField(allow_null=True)
    finished_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()
    source_job_id = serializers.UUIDField(allow_null=True)

    def to_representation(self, instance: ImportJob):
        return {
            "id": str(instance.id),
            "workspace_id": str(instance.workspace_id),
            "template_id": str(instance.template_id),
            "template_version_id": str(instance.template_version_id),
            "snapshot_id": str(instance.snapshot_id),
            "kind": instance.kind,
            "strategy": instance.strategy,
            "sandbox_project_key": instance.sandbox_project_key,
            "status": instance.status,
            "stage": instance.stage,
            "trigger": instance.trigger,
            "progress_current": instance.progress_current,
            "progress_total": instance.progress_total,
            "summary": instance.summary or {},
            "error_message": instance.error_message,
            "triggered_by_id": str(instance.triggered_by_id) if instance.triggered_by_id else None,
            "started_at": instance.started_at,
            "finished_at": instance.finished_at,
            "created_at": instance.created_at,
            "source_job_id": str(instance.source_job_id) if instance.source_job_id else None,
        }


class ImportRowSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    sheet_name = serializers.CharField()
    row_index = serializers.IntegerField()
    source_row = serializers.JSONField()
    rule_id = serializers.UUIDField(allow_null=True)
    issue_type_id = serializers.CharField()
    issue_type_name = serializers.CharField()
    local_key = serializers.CharField()
    parent_key = serializers.CharField()
    fields = serializers.JSONField()
    matched = serializers.BooleanField()

    def to_representation(self, instance: ImportRow):
        return {
            "id": str(instance.id),
            "sheet_name": instance.sheet_name,
            "row_index": instance.row_index,
            "source_row": instance.source_row,
            "rule_id": str(instance.rule_id) if instance.rule_id else None,
            "issue_type_id": instance.issue_type_id,
            "issue_type_name": instance.issue_type_name,
            "local_key": instance.local_key,
            "parent_key": instance.parent_key,
            "fields": instance.fields or {},
            "matched": instance.matched,
        }


class ImportValidationErrorSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    row_id = serializers.UUIDField(allow_null=True)
    row_index = serializers.IntegerField(allow_null=True)
    severity = serializers.CharField()
    code = serializers.CharField()
    field = serializers.CharField()
    message = serializers.CharField()

    def to_representation(self, instance: ImportValidationError):
        return {
            "id": str(instance.id),
            "row_id": str(instance.row_id) if instance.row_id else None,
            "row_index": instance.row.row_index if instance.row_id else None,
            "severity": instance.severity,
            "code": instance.code,
            "field": instance.field,
            "message": instance.message,
        }


class ImportJobProgressSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    stage = serializers.CharField()
    progress_current = serializers.IntegerField()
    progress_total = serializers.IntegerField()
    percent = serializers.IntegerField()
    cancellable = serializers.BooleanField()
    errors = ImportValidationErrorSerializer(many=True)


class PublishPlanItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    row_id = serializers.UUIDField()
    parent_item_id = serializers.UUIDField(allow_null=True)
    action = serializers.CharField()
    status = serializers.CharField()
    sort_order = serializers.IntegerField()
    depth = serializers.IntegerField()
    local_key = serializers.CharField()
    parent_key = serializers.CharField()
    issue_type_id = serializers.CharField()
    issue_type_name = serializers.CharField()
    fields = serializers.JSONField()
    sheet_name = serializers.CharField()
    row_index = serializers.IntegerField()
    jira_issue_key = serializers.CharField(allow_blank=True)
    jira_issue_id = serializers.CharField(allow_blank=True)
    idempotency_key = serializers.CharField(allow_blank=True)
    attempt_count = serializers.IntegerField()
    last_error = serializers.CharField(allow_blank=True)

    def to_representation(self, instance: PublishPlanItem):
        return {
            "id": str(instance.id),
            "row_id": str(instance.row_id),
            "parent_item_id": str(instance.parent_item_id) if instance.parent_item_id else None,
            "action": instance.action,
            "status": instance.status,
            "sort_order": instance.sort_order,
            "depth": instance.depth,
            "local_key": instance.local_key,
            "parent_key": instance.parent_key,
            "issue_type_id": instance.issue_type_id,
            "issue_type_name": instance.issue_type_name,
            "fields": instance.fields or {},
            "sheet_name": instance.row.sheet_name,
            "row_index": instance.row.row_index,
            "jira_issue_key": instance.jira_issue_key,
            "jira_issue_id": instance.jira_issue_id,
            "idempotency_key": instance.idempotency_key,
            "attempt_count": instance.attempt_count,
            "last_error": instance.last_error,
            "link_status": instance.link_status,
            "link_error": instance.link_error,
            "duplicate_keys": instance.duplicate_keys or [],
        }
