"""Serializers for import templates and versions."""
from rest_framework import serializers

from templates.constants import (
    MAX_TEMPLATE_DESCRIPTION_LENGTH,
    MAX_TEMPLATE_NAME_LENGTH,
    MAX_VERSION_NOTE_LENGTH,
    MIN_TEMPLATE_NAME_LENGTH,
    SOURCE_TYPE_CHOICES,
)
from templates.models import ImportTemplate, MappingSourceKind, TemplateFieldMapping, TemplateRule, TemplateVersion
from templates.services.templates import latest_version


class TemplateFieldMappingSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    position = serializers.IntegerField()
    jira_field_key = serializers.CharField()
    jira_field_name = serializers.CharField()
    source_kind = serializers.ChoiceField(choices=MappingSourceKind.choices)
    config = serializers.JSONField()


class TemplateRuleSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    position = serializers.IntegerField()
    issue_type_id = serializers.CharField()
    issue_type_name = serializers.CharField()
    parent_rule_id = serializers.UUIDField(allow_null=True)
    key_column = serializers.CharField()
    parent_column = serializers.CharField()
    row_filter = serializers.JSONField()
    mappings = TemplateFieldMappingSerializer(many=True)

    def to_representation(self, instance: TemplateRule):
        mappings = list(instance.mappings.all())
        return {
            "id": str(instance.id),
            "name": instance.name,
            "position": instance.position,
            "issue_type_id": instance.issue_type_id,
            "issue_type_name": instance.issue_type_name,
            "parent_rule_id": str(instance.parent_rule_id) if instance.parent_rule_id else None,
            "key_column": instance.key_column,
            "parent_column": instance.parent_column,
            "row_filter": instance.row_filter or {},
            "mappings": TemplateFieldMappingSerializer(mappings, many=True).data,
        }


class TemplateVersionSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    version_number = serializers.IntegerField()
    status = serializers.CharField()
    note = serializers.CharField()
    based_on_version_number = serializers.IntegerField(allow_null=True)
    created_by_id = serializers.UUIDField(allow_null=True)
    published_by_id = serializers.UUIDField(allow_null=True)
    published_at = serializers.DateTimeField(allow_null=True)
    submitted_at = serializers.DateTimeField(allow_null=True)
    reviewed_at = serializers.DateTimeField(allow_null=True)
    reviewed_by_id = serializers.UUIDField(allow_null=True)
    review_decision = serializers.CharField(allow_blank=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()

    def to_representation(self, instance: TemplateVersion):
        return {
            "id": str(instance.id),
            "version_number": instance.version_number,
            "status": instance.status,
            "note": instance.note,
            "based_on_version_number": instance.based_on_version_number,
            "created_by_id": str(instance.created_by_id) if instance.created_by_id else None,
            "published_by_id": str(instance.published_by_id) if instance.published_by_id else None,
            "published_at": instance.published_at,
            "submitted_at": instance.submitted_at,
            "reviewed_at": instance.reviewed_at,
            "reviewed_by_id": str(instance.reviewed_by_id) if instance.reviewed_by_id else None,
            "review_decision": instance.review_decision,
            "created_at": instance.created_at,
            "updated_at": instance.updated_at,
        }


class TemplateVersionSerializer(TemplateVersionSummarySerializer):
    rules = TemplateRuleSerializer(many=True)

    def to_representation(self, instance: TemplateVersion):
        data = super().to_representation(instance)
        data["template_id"] = str(instance.template_id)
        data["rules"] = TemplateRuleSerializer(list(instance.rules.all()), many=True).data
        return data


class ImportTemplateSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    workspace_id = serializers.UUIDField()
    name = serializers.CharField()
    description = serializers.CharField()
    jira_connection_id = serializers.UUIDField()
    jira_project_key = serializers.CharField()
    source_type = serializers.CharField()
    source_id = serializers.UUIDField(allow_null=True)
    is_active = serializers.BooleanField()
    published_version_id = serializers.UUIDField(allow_null=True)
    library_status = serializers.CharField()
    is_featured = serializers.BooleanField()
    is_recommended = serializers.BooleanField()
    forked_from_id = serializers.UUIDField(allow_null=True)
    forked_from_version_id = serializers.UUIDField(allow_null=True)
    last_validated_at = serializers.DateTimeField(allow_null=True)
    compatibility_status = serializers.CharField()
    latest_version = TemplateVersionSummarySerializer(allow_null=True)
    created_by_id = serializers.UUIDField(allow_null=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()

    def to_representation(self, instance: ImportTemplate):
        current = latest_version(instance)
        return {
            "id": str(instance.id),
            "workspace_id": str(instance.workspace_id),
            "name": instance.name,
            "description": instance.description,
            "jira_connection_id": str(instance.jira_connection_id),
            "jira_project_key": instance.jira_connection.project_key,
            "source_type": instance.source_type,
            "source_id": str(instance.source_id) if instance.source_id else None,
            "is_active": instance.is_active,
            "published_version_id": str(instance.published_version_id) if instance.published_version_id else None,
            "library_status": instance.library_status,
            "is_featured": instance.is_featured,
            "is_recommended": instance.is_recommended,
            "forked_from_id": str(instance.forked_from_id) if instance.forked_from_id else None,
            "forked_from_version_id": (
                str(instance.forked_from_version_id) if instance.forked_from_version_id else None
            ),
            "last_validated_at": instance.last_validated_at,
            "compatibility_status": instance.compatibility_status,
            "latest_version": TemplateVersionSummarySerializer(current).data if current else None,
            "created_by_id": str(instance.created_by_id) if instance.created_by_id else None,
            "created_at": instance.created_at,
            "updated_at": instance.updated_at,
        }


class ImportTemplateCreateSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=MIN_TEMPLATE_NAME_LENGTH, max_length=MAX_TEMPLATE_NAME_LENGTH)
    description = serializers.CharField(
        max_length=MAX_TEMPLATE_DESCRIPTION_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    jira_connection_id = serializers.UUIDField()
    source_type = serializers.ChoiceField(
        choices=SOURCE_TYPE_CHOICES,
        required=False,
        allow_blank=True,
        default="",
    )
    source_id = serializers.UUIDField(required=False, allow_null=True)
    note = serializers.CharField(
        max_length=MAX_VERSION_NOTE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Name is required.")
        return cleaned

    def validate(self, attrs):
        source_type = attrs.get("source_type") or ""
        source_id = attrs.get("source_id")
        if bool(source_type) != bool(source_id):
            raise serializers.ValidationError(
                {"source_id": ["Provide both source_type and source_id, or neither."]},
            )
        attrs["source_type"] = source_type
        return attrs


class ImportTemplateUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(
        min_length=MIN_TEMPLATE_NAME_LENGTH,
        max_length=MAX_TEMPLATE_NAME_LENGTH,
        required=False,
    )
    description = serializers.CharField(
        max_length=MAX_TEMPLATE_DESCRIPTION_LENGTH,
        required=False,
        allow_blank=True,
    )
    jira_connection_id = serializers.UUIDField(required=False)
    source_type = serializers.ChoiceField(choices=SOURCE_TYPE_CHOICES, required=False, allow_blank=True)
    source_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Name is required.")
        return cleaned

    def validate(self, attrs):
        has_type = "source_type" in attrs
        has_id = "source_id" in attrs
        if has_type != has_id:
            raise serializers.ValidationError(
                {"source_id": ["Provide both source_type and source_id, or neither."]},
            )
        if has_type:
            source_type = attrs.get("source_type") or ""
            source_id = attrs.get("source_id")
            if bool(source_type) != bool(source_id):
                raise serializers.ValidationError(
                    {"source_id": ["Provide both source_type and source_id, or neither."]},
                )
            attrs["source_type"] = source_type
        return attrs


class TemplateVersionCreateSerializer(serializers.Serializer):
    note = serializers.CharField(
        max_length=MAX_VERSION_NOTE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    source_version_id = serializers.UUIDField(required=False, allow_null=True)


class TemplateVersionUpdateSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=MAX_VERSION_NOTE_LENGTH, allow_blank=True)


class MappingWriteSerializer(serializers.Serializer):
    jira_field_key = serializers.CharField(max_length=255)
    jira_field_name = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    source_kind = serializers.ChoiceField(choices=MappingSourceKind.choices)
    config = serializers.JSONField()
    position = serializers.IntegerField(required=False, min_value=0)


class RuleWriteSerializer(serializers.Serializer):
    client_key = serializers.CharField(max_length=64)
    name = serializers.CharField(max_length=255)
    position = serializers.IntegerField(required=False, min_value=0)
    issue_type_id = serializers.CharField(max_length=64)
    issue_type_name = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    parent_client_key = serializers.CharField(max_length=64, required=False, allow_blank=True, allow_null=True)
    key_column = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    parent_column = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    row_filter = serializers.JSONField(required=False)
    mappings = MappingWriteSerializer(many=True, required=False, default=list)

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Name is required.")
        return cleaned


class RulesReplaceSerializer(serializers.Serializer):
    rules = RuleWriteSerializer(many=True)


class ValidationIssueSerializer(serializers.Serializer):
    severity = serializers.CharField()
    code = serializers.CharField()
    message = serializers.CharField()
    rule_id = serializers.CharField(required=False, allow_null=True)
    field = serializers.CharField(required=False, allow_null=True)


class TemplateValidationSerializer(serializers.Serializer):
    valid = serializers.BooleanField()
    dry_run_allowed = serializers.BooleanField()
    error_count = serializers.IntegerField()
    warning_count = serializers.IntegerField()
    issues = ValidationIssueSerializer(many=True)


class FieldHintSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    jira_id = serializers.CharField()
    is_custom = serializers.BooleanField()
    template_field_type = serializers.CharField()
    is_required = serializers.BooleanField()


class IssueTypeFieldHintsSerializer(serializers.Serializer):
    jira_id = serializers.CharField()
    name = serializers.CharField()
    hierarchy_level = serializers.IntegerField(allow_null=True)
    is_subtask = serializers.BooleanField()
    required_fields = FieldHintSerializer(many=True)
    optional_fields = FieldHintSerializer(many=True)
    notes = serializers.ListField(child=serializers.CharField())


class ConnectionFieldHintsSerializer(serializers.Serializer):
    connection_id = serializers.UUIDField()
    project_key = serializers.CharField()
    metadata_status = serializers.CharField()
    issue_types = IssueTypeFieldHintsSerializer(many=True)


class ImportTemplateCopySerializer(serializers.Serializer):
    name = serializers.CharField(min_length=MIN_TEMPLATE_NAME_LENGTH, max_length=MAX_TEMPLATE_NAME_LENGTH)
    description = serializers.CharField(
        max_length=MAX_TEMPLATE_DESCRIPTION_LENGTH,
        required=False,
        allow_blank=True,
    )
    jira_connection_id = serializers.UUIDField(required=False)

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Name is required.")
        return cleaned


class CoverageRequiredFieldSerializer(serializers.Serializer):
    key = serializers.CharField()
    mapped = serializers.BooleanField()
    empty_count = serializers.IntegerField()
    filled_count = serializers.IntegerField()


class CoverageIssueTypeSerializer(serializers.Serializer):
    rule_id = serializers.UUIDField()
    name = serializers.CharField()
    issue_type_id = serializers.CharField(allow_blank=True)
    matched_rows = serializers.IntegerField()
    required_fields = CoverageRequiredFieldSerializer(many=True)


class CoverageRiskSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    rule_id = serializers.UUIDField(allow_null=True)
    field = serializers.CharField(allow_null=True, required=False)


class CoverageUnusedSerializer(serializers.Serializer):
    rule_id = serializers.UUIDField()
    jira_field_key = serializers.CharField()


class FieldCoverageSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    mode = serializers.CharField()
    row_count = serializers.IntegerField()
    issue_types = CoverageIssueTypeSerializer(many=True)
    high_risk = CoverageRiskSerializer(many=True)
    unused_mappings = CoverageUnusedSerializer(many=True)


class MigrationIssueSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    severity = serializers.CharField()
    field = serializers.CharField(required=False, allow_null=True)
    issue_type_id = serializers.CharField(required=False, allow_null=True)


class MigrationReportSerializer(serializers.Serializer):
    template_id = serializers.UUIDField()
    published_version_id = serializers.UUIDField(allow_null=True)
    publish_blocked = serializers.BooleanField()
    compatibility_status = serializers.CharField()
    issues = MigrationIssueSerializer(many=True)


class PublishConfirmSerializer(serializers.Serializer):
    confirm_migration = serializers.BooleanField(required=False, default=False)


class TemplateShareSerializer(serializers.Serializer):
    featured = serializers.BooleanField(required=False, default=False)
    recommended = serializers.BooleanField(required=False, default=False)


class PreviewRowRequestSerializer(serializers.Serializer):
    row = serializers.DictField()
    rule_id = serializers.UUIDField(required=False, allow_null=True)


class PreviewStepSerializer(serializers.Serializer):
    op = serializers.CharField()
    before = serializers.CharField(allow_blank=True)
    after = serializers.CharField(allow_blank=True)


class PreviewFieldSerializer(serializers.Serializer):
    jira_field_key = serializers.CharField()
    jira_field_name = serializers.CharField(allow_blank=True)
    value = serializers.CharField(allow_blank=True)
    steps = PreviewStepSerializer(many=True)


class PreviewRuleErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    field = serializers.CharField()
    message = serializers.CharField()


class PreviewRuleSerializer(serializers.Serializer):
    rule_id = serializers.UUIDField()
    rule_name = serializers.CharField()
    issue_type_id = serializers.CharField(allow_blank=True)
    issue_type_name = serializers.CharField(allow_blank=True)
    parent_key = serializers.CharField(allow_blank=True)
    fields = PreviewFieldSerializer(many=True)
    errors = PreviewRuleErrorSerializer(many=True)


class PreviewRowResponseSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    matched = serializers.BooleanField()
    rules = PreviewRuleSerializer(many=True)


class ReviewDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approved", "rejected"])
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class ReviewCommentSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    author_id = serializers.UUIDField(allow_null=True, read_only=True)
    body = serializers.CharField()
    created_at = serializers.DateTimeField(read_only=True)

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "author_id": str(instance.author_id) if instance.author_id else None,
            "body": instance.body,
            "created_at": instance.created_at,
        }


class ReviewCommentWriteSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000)

    def validate_body(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Comment cannot be empty.")
        return cleaned


class VersionCompareSerializer(serializers.Serializer):
    left_version_id = serializers.UUIDField()
    right_version_id = serializers.UUIDField()
    left_version_number = serializers.IntegerField()
    right_version_number = serializers.IntegerField()
    added_rules = serializers.ListField(child=serializers.CharField())
    removed_rules = serializers.ListField(child=serializers.CharField())
    changed_rules = serializers.ListField(child=serializers.DictField())


class LookupEntrySerializer(serializers.Serializer):
    source_value = serializers.CharField(max_length=512)
    target_value = serializers.CharField(max_length=512, allow_blank=True)


class LookupTableSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    workspace_id = serializers.UUIDField()
    name = serializers.CharField()
    description = serializers.CharField()
    is_active = serializers.BooleanField()
    entries = LookupEntrySerializer(many=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "workspace_id": str(instance.workspace_id),
            "name": instance.name,
            "description": instance.description,
            "is_active": instance.is_active,
            "entries": [
                {"source_value": entry.source_value, "target_value": entry.target_value}
                for entry in instance.entries.all()
            ],
            "created_at": instance.created_at,
            "updated_at": instance.updated_at,
        }


class LookupTableWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    entries = LookupEntrySerializer(many=True, required=False, default=list)

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Name is required.")
        return cleaned


class LookupTableUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    entries = LookupEntrySerializer(many=True, required=False)

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Name is required.")
        return cleaned
