"""Required and optional Jira fields per issue type, for the template constructor."""
from accounts.models import User
from jira.models import JiraProjectMetadata, JiraSyncStatus
from jira.services.connection import get_connection


def _field_payload(field) -> dict:
    return {
        "key": field.key,
        "name": field.name,
        "jira_id": field.jira_id,
        "is_custom": field.is_custom,
        "template_field_type": field.template_field_type,
        "is_required": field.is_required,
    }


def issue_type_field_hints(*, workspace_id, connection_id, user: User) -> dict:
    connection = get_connection(workspace_id=workspace_id, connection_id=connection_id, user=user)
    try:
        metadata = connection.project_metadata
    except JiraProjectMetadata.DoesNotExist:
        metadata = None

    if metadata is None:
        return {
            "connection_id": str(connection.id),
            "project_key": connection.project_key,
            "metadata_status": JiraSyncStatus.PENDING,
            "issue_types": [],
        }

    fields = list(metadata.fields.all().order_by("name"))
    required = [item for item in fields if item.is_required]
    optional = [item for item in fields if not item.is_required]
    issue_types = []
    for issue_type in metadata.issue_types.all().order_by("name"):
        notes = []
        type_required = list(required)
        if issue_type.is_subtask:
            notes.append("Sub-task rules must declare a parent rule before dry-run.")
        issue_types.append(
            {
                "jira_id": issue_type.jira_id,
                "name": issue_type.name,
                "hierarchy_level": issue_type.hierarchy_level,
                "is_subtask": issue_type.is_subtask,
                "required_fields": [_field_payload(item) for item in type_required],
                "optional_fields": [_field_payload(item) for item in optional],
                "notes": notes,
            },
        )
    return {
        "connection_id": str(connection.id),
        "project_key": metadata.project_key or connection.project_key,
        "metadata_status": metadata.status,
        "issue_types": issue_types,
    }
