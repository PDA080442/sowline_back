"""Test factories for import templates."""
from accounts.tests.factories import ActiveUserFactory
from jira.tests.factories import create_jira_connection
from templates.models import (
    ImportTemplate,
    MappingSourceKind,
    TemplateFieldMapping,
    TemplateRule,
    TemplateVersion,
    TemplateVersionStatus,
)
from tenants.tests.factories import create_workspace_with_owner


def create_template_with_draft(*, user=None, workspace=None, connection=None, name="Sprint backlog", **kwargs):
    user = user or ActiveUserFactory()
    workspace = workspace or create_workspace_with_owner(user=user)
    connection = connection or create_jira_connection(workspace=workspace, user=user)
    template = ImportTemplate.objects.create(
        workspace=workspace,
        name=name,
        description=kwargs.get("description", ""),
        jira_connection=connection,
        source_type=kwargs.get("source_type", ""),
        source_id=kwargs.get("source_id"),
        created_by=user,
        is_active=kwargs.get("is_active", True),
    )
    version = TemplateVersion.objects.create(
        template=template,
        version_number=1,
        status=kwargs.get("status", TemplateVersionStatus.DRAFT),
        note=kwargs.get("note", ""),
        created_by=user,
    )
    return template, version


def make_version_publishable(template, version):
    """Attach fresh Jira metadata and a Story rule that maps summary."""
    from jira.models import JiraField, JiraIssueType, JiraProjectMetadata, JiraSyncStatus
    from jira.tests.factories import create_jira_metadata

    try:
        metadata = template.jira_connection.project_metadata
    except JiraProjectMetadata.DoesNotExist:
        metadata = None
    if metadata is None:
        metadata = create_jira_metadata(connection=template.jira_connection, status=JiraSyncStatus.FRESH)
    else:
        metadata.status = JiraSyncStatus.FRESH
        metadata.save(update_fields=["status", "updated_at"])
    if not metadata.issue_types.filter(jira_id="10000").exists():
        JiraIssueType.objects.create(
            metadata=metadata,
            jira_id="10000",
            name="Epic",
            hierarchy_level=1,
            is_subtask=False,
        )
    if not metadata.issue_types.filter(jira_id="10001").exists():
        JiraIssueType.objects.create(
            metadata=metadata,
            jira_id="10001",
            name="Story",
            hierarchy_level=0,
            is_subtask=False,
        )
    if not metadata.fields.filter(key="summary").exists():
        JiraField.objects.create(
            metadata=metadata,
            jira_id="summary",
            key="summary",
            name="Summary",
            is_required=True,
            template_field_type="text",
        )
    if not version.rules.exists():
        add_rule(version)
    return metadata


def add_rule(version, *, name="Story", position=0, issue_type_id="10001", parent=None, **kwargs):
    rule = TemplateRule.objects.create(
        version=version,
        name=name,
        position=position,
        issue_type_id=issue_type_id,
        issue_type_name=kwargs.get("issue_type_name", name),
        parent_rule=parent,
        key_column=kwargs.get("key_column", "Key"),
        parent_column=kwargs.get("parent_column", ""),
        row_filter=kwargs.get("row_filter", {"column": "Type", "equals": name}),
    )
    TemplateFieldMapping.objects.create(
        rule=rule,
        position=0,
        jira_field_key=kwargs.get("jira_field_key", "summary"),
        jira_field_name="Summary",
        source_kind=MappingSourceKind.COLUMN,
        config={"column": "Summary"},
    )
    return rule
