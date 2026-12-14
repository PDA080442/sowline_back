"""API tests for column mapping and template validation."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from jira.models import JiraField, JiraIssueType
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.models import WorkspaceMembership, WorkspaceRole
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


@pytest.fixture
def editor_client():
    user = ActiveUserFactory(email="editor-mapping@example.com")
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def _rules_url(workspace_id, template_id, version_id):
    return f"/api/workspaces/{workspace_id}/import-templates/{template_id}/versions/{version_id}/rules/"


def _validate_url(workspace_id, template_id, version_id):
    return f"/api/workspaces/{workspace_id}/import-templates/{template_id}/versions/{version_id}/validate/"


def _publish_url(workspace_id, template_id, version_id):
    return f"/api/workspaces/{workspace_id}/import-templates/{template_id}/versions/{version_id}/publish/"


def _story_rules():
    return {
        "rules": [
            {
                "client_key": "story",
                "name": "Story",
                "position": 0,
                "issue_type_id": "10001",
                "issue_type_name": "Story",
                "key_column": "Key",
                "row_filter": {"column": "Type", "equals": "Story"},
                "mappings": [
                    {
                        "jira_field_key": "summary",
                        "jira_field_name": "Summary",
                        "source_kind": "column",
                        "config": {"column": "Summary"},
                    },
                    {
                        "jira_field_key": "labels",
                        "source_kind": "concat",
                        "config": {"columns": ["Area", "Component"], "separator": ","},
                    },
                ],
            }
        ]
    }


def test_replace_rules_and_publish(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    metadata = make_version_publishable(template, version)
    version.rules.all().delete()
    JiraField.objects.create(
        metadata=metadata,
        jira_id="labels",
        key="labels",
        name="Labels",
        schema_type="array",
        is_required=False,
        template_field_type="labels",
    )

    saved = client.put(_rules_url(workspace.id, template.id, version.id), _story_rules(), format="json")
    assert saved.status_code == status.HTTP_200_OK
    assert saved.data["rules"][0]["mappings"][1]["source_kind"] == "concat"

    report = client.post(_validate_url(workspace.id, template.id, version.id))
    assert report.status_code == status.HTTP_200_OK
    assert report.data["valid"] is True
    assert report.data["dry_run_allowed"] is True

    published = client.post(_publish_url(workspace.id, template.id, version.id))
    assert published.status_code == status.HTTP_200_OK
    assert published.data["status"] == "published"


def test_missing_required_field_blocks_publish(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    version.rules.all().delete()
    payload = _story_rules()
    payload["rules"][0]["mappings"] = [
        {
            "jira_field_key": "labels",
            "source_kind": "constant",
            "config": {"value": "import"},
        }
    ]
    metadata = template.jira_connection.project_metadata
    JiraField.objects.create(
        metadata=metadata,
        jira_id="labels",
        key="labels",
        name="Labels",
        is_required=False,
        template_field_type="labels",
    )
    assert client.put(_rules_url(workspace.id, template.id, version.id), payload, format="json").status_code == 200
    report = client.post(_validate_url(workspace.id, template.id, version.id))
    assert report.data["valid"] is False
    assert any(item["code"] == "MISSING_REQUIRED_FIELD" for item in report.data["issues"])
    blocked = client.post(_publish_url(workspace.id, template.id, version.id))
    assert blocked.status_code == status.HTTP_400_BAD_REQUEST
    assert blocked.data["code"] == "TEMPLATE_INVALID"


def test_subtask_without_parent_is_invalid(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    metadata = make_version_publishable(template, version)
    JiraIssueType.objects.create(
        metadata=metadata,
        jira_id="10002",
        name="Sub-task",
        hierarchy_level=-1,
        is_subtask=True,
    )
    payload = {
        "rules": [
            {
                "client_key": "sub",
                "name": "Sub-task",
                "issue_type_id": "10002",
                "mappings": [
                    {"jira_field_key": "summary", "source_kind": "constant", "config": {"value": "Child"}},
                ],
            }
        ]
    }
    assert client.put(_rules_url(workspace.id, template.id, version.id), payload, format="json").status_code == 200
    report = client.post(_validate_url(workspace.id, template.id, version.id))
    assert any(item["code"] == "SUBTASK_PARENT_REQUIRED" for item in report.data["issues"])


def test_viewer_cannot_replace_rules(editor_client):
    _client, owner = editor_client
    workspace = create_workspace_with_owner(user=owner)
    template, version = create_template_with_draft(user=owner, workspace=workspace)
    viewer = ActiveUserFactory(email="viewer-mapping@example.com")
    WorkspaceMembership.objects.create(user=viewer, workspace=workspace, role=WorkspaceRole.VIEWER)
    client = APIClient()
    client.force_authenticate(user=viewer)
    response = client.put(_rules_url(workspace.id, template.id, version.id), _story_rules(), format="json")
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_duplicate_field_rejected(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    payload = _story_rules()
    payload["rules"][0]["mappings"].append(
        {"jira_field_key": "summary", "source_kind": "constant", "config": {"value": "x"}},
    )
    response = client.put(_rules_url(workspace.id, template.id, version.id), payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_published_rules_are_frozen(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    assert client.post(_publish_url(workspace.id, template.id, version.id)).status_code == 200
    response = client.put(_rules_url(workspace.id, template.id, version.id), _story_rules(), format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["code"] == "VERSION_NOT_EDITABLE"
