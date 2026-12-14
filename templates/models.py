"""Import templates: versioned mapping of source rows onto Jira issues."""
import uuid

from django.conf import settings
from django.db import models

from templates.constants import (
    MAX_COLUMN_NAME_LENGTH,
    MAX_FIELD_KEY_LENGTH,
    MAX_FIELD_NAME_LENGTH,
    MAX_ISSUE_TYPE_ID_LENGTH,
    MAX_ISSUE_TYPE_NAME_LENGTH,
    MAX_RULE_NAME_LENGTH,
    MAX_SOURCE_KIND_LENGTH,
    MAX_TEMPLATE_DESCRIPTION_LENGTH,
    MAX_TEMPLATE_NAME_LENGTH,
    MAX_VERSION_NOTE_LENGTH,
    SOURCE_TYPE_CHOICES,
)


class TemplateVersionStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    IN_REVIEW = "in_review", "In review"
    PUBLISHED = "published", "Published"
    ARCHIVED = "archived", "Archived"


class ReviewDecision(models.TextChoices):
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class LibraryStatus(models.TextChoices):
    PRIVATE = "private", "Private"
    SHARED = "shared", "Shared"


class CompatibilityStatus(models.TextChoices):
    UNKNOWN = "unknown", "Unknown"
    COMPATIBLE = "compatible", "Compatible"
    INCOMPATIBLE = "incompatible", "Incompatible"


class MappingSourceKind(models.TextChoices):
    COLUMN = "column", "Column"
    CONSTANT = "constant", "Constant"
    CONCAT = "concat", "Concat"
    LOOKUP = "lookup", "Lookup"
    FALLBACK = "fallback", "Fallback"
    DEFAULT = "default", "Default"
    ENUM_MAPPING = "enum_mapping", "Enum mapping"
    PIPELINE = "pipeline", "Pipeline"


class ImportTemplate(models.Model):
    """Workspace template bound to one Jira connection and optional source."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "tenants.Workspace",
        on_delete=models.CASCADE,
        related_name="import_templates",
    )
    name = models.CharField(max_length=MAX_TEMPLATE_NAME_LENGTH)
    description = models.CharField(
        max_length=MAX_TEMPLATE_DESCRIPTION_LENGTH,
        blank=True,
        default="",
    )
    jira_connection = models.ForeignKey(
        "jira.JiraConnection",
        on_delete=models.PROTECT,
        related_name="import_templates",
    )
    source_type = models.CharField(
        max_length=16,
        choices=SOURCE_TYPE_CHOICES,
        blank=True,
        default="",
    )
    source_id = models.UUIDField(null=True, blank=True)
    published_version = models.ForeignKey(
        "TemplateVersion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    library_status = models.CharField(
        max_length=16,
        choices=LibraryStatus.choices,
        default=LibraryStatus.PRIVATE,
    )
    is_featured = models.BooleanField(default=False)
    is_recommended = models.BooleanField(default=False)
    forked_from = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="forks",
    )
    forked_from_version = models.ForeignKey(
        "TemplateVersion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="forked_templates",
    )
    last_validated_at = models.DateTimeField(null=True, blank=True)
    compatibility_status = models.CharField(
        max_length=16,
        choices=CompatibilityStatus.choices,
        default=CompatibilityStatus.UNKNOWN,
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_import_templates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["workspace", "is_active"]),
            models.Index(fields=["workspace", "jira_connection"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                condition=models.Q(is_active=True),
                name="unique_active_import_template_name_per_workspace",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class TemplateVersion(models.Model):
    """Immutable-once-published revision of a template's rules."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    template = models.ForeignKey(
        ImportTemplate,
        on_delete=models.CASCADE,
        related_name="versions",
    )
    version_number = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16,
        choices=TemplateVersionStatus.choices,
        default=TemplateVersionStatus.DRAFT,
    )
    note = models.CharField(max_length=MAX_VERSION_NOTE_LENGTH, blank=True, default="")
    based_on_version_number = models.PositiveIntegerField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_template_versions",
    )
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="published_template_versions",
    )
    published_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_template_versions",
    )
    review_decision = models.CharField(
        max_length=16,
        choices=ReviewDecision.choices,
        blank=True,
        default="",
    )
    rules_snapshot = models.JSONField(default=dict, blank=True)
    settings_snapshot = models.JSONField(default=dict, blank=True)
    metadata_snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-version_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "version_number"],
                name="unique_template_version_number",
            ),
        ]
        indexes = [
            models.Index(fields=["template", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.template_id} v{self.version_number} ({self.status})"


class TemplateReviewComment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(
        TemplateVersion,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="template_review_comments",
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Comment on {self.version_id}"


class TemplateRule(models.Model):
    """One issue-type bucket inside a template version, with optional parent."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(
        TemplateVersion,
        on_delete=models.CASCADE,
        related_name="rules",
    )
    name = models.CharField(max_length=MAX_RULE_NAME_LENGTH)
    position = models.PositiveIntegerField(default=0)
    issue_type_id = models.CharField(max_length=MAX_ISSUE_TYPE_ID_LENGTH, blank=True, default="")
    issue_type_name = models.CharField(max_length=MAX_ISSUE_TYPE_NAME_LENGTH, blank=True, default="")
    parent_rule = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="child_rules",
    )
    key_column = models.CharField(max_length=MAX_COLUMN_NAME_LENGTH, blank=True, default="")
    parent_column = models.CharField(max_length=MAX_COLUMN_NAME_LENGTH, blank=True, default="")
    row_filter = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["position", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "position"],
                name="unique_template_rule_position",
            ),
        ]
        indexes = [
            models.Index(fields=["version"]),
        ]

    def __str__(self) -> str:
        return self.name


class TemplateFieldMapping(models.Model):
    """Maps one Jira field on a rule to a source column or transform."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rule = models.ForeignKey(
        TemplateRule,
        on_delete=models.CASCADE,
        related_name="mappings",
    )
    position = models.PositiveIntegerField(default=0)
    jira_field_key = models.CharField(max_length=MAX_FIELD_KEY_LENGTH)
    jira_field_name = models.CharField(max_length=MAX_FIELD_NAME_LENGTH, blank=True, default="")
    source_kind = models.CharField(max_length=MAX_SOURCE_KIND_LENGTH, choices=MappingSourceKind.choices)
    config = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["position", "jira_field_key"]
        constraints = [
            models.UniqueConstraint(
                fields=["rule", "jira_field_key"],
                name="unique_template_field_mapping_per_rule",
            ),
        ]
        indexes = [
            models.Index(fields=["rule"]),
        ]

    def __str__(self) -> str:
        return f"{self.jira_field_key} ({self.source_kind})"


class LookupTable(models.Model):
    """Reusable source-value to Jira-value dictionary inside a workspace."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "tenants.Workspace",
        on_delete=models.CASCADE,
        related_name="lookup_tables",
    )
    name = models.CharField(max_length=255)
    description = models.CharField(max_length=2000, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_lookup_tables",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                condition=models.Q(is_active=True),
                name="unique_active_lookup_table_name_per_workspace",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "is_active"]),
        ]

    def __str__(self) -> str:
        return self.name


class LookupEntry(models.Model):
    table = models.ForeignKey(
        LookupTable,
        on_delete=models.CASCADE,
        related_name="entries",
    )
    source_value = models.CharField(max_length=512)
    target_value = models.CharField(max_length=512, blank=True, default="")

    class Meta:
        ordering = ["source_value"]
        constraints = [
            models.UniqueConstraint(
                fields=["table", "source_value"],
                name="unique_lookup_entry_source_per_table",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.source_value} -> {self.target_value}"
