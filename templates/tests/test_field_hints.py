"""Field hints and dry-run gate severity."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


@pytest.fixture
def editor_client():
    user = ActiveUserFactory(email="editor-hints@example.com")
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def test_field_hints_list_required_summary(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    response = client.get(
        f"/api/workspaces/{workspace.id}/jira-connections/{template.jira_connection_id}/field-hints/",
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.data["metadata_status"] == "fresh"
    story = next(item for item in response.data["issue_types"] if item["jira_id"] == "10001")
    assert any(field["key"] == "summary" and field["is_required"] for field in story["required_fields"])
    assert all(not field["is_required"] for field in story["optional_fields"])


def test_field_hints_without_metadata(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, _version = create_template_with_draft(user=user, workspace=workspace)
    response = client.get(
        f"/api/workspaces/{workspace.id}/jira-connections/{template.jira_connection_id}/field-hints/",
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.data["issue_types"] == []
    assert response.data["metadata_status"] == "pending"


def test_warnings_do_not_block_dry_run(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    payload = {
        "rules": [
            {
                "client_key": "epic",
                "name": "Epic",
                "position": 0,
                "issue_type_id": "10000",
                "mappings": [
                    {"jira_field_key": "summary", "source_kind": "column", "config": {"column": "Summary"}},
                ],
            },
            {
                "client_key": "story",
                "name": "Story",
                "position": 1,
                "issue_type_id": "10001",
                "parent_client_key": "epic",
                "parent_column": "",
                "mappings": [
                    {"jira_field_key": "summary", "source_kind": "column", "config": {"column": "Summary"}},
                ],
            },
        ],
    }
    saved = client.put(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/rules/",
        payload,
        format="json",
    )
    assert saved.status_code == status.HTTP_200_OK
    report = client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/validate/",
    )
    assert report.status_code == status.HTTP_200_OK
    assert any(item["code"] == "PARENT_COLUMN_MISSING" and item["severity"] == "warning" for item in report.data["issues"])
    assert report.data["dry_run_allowed"] is True
    assert report.data["valid"] is True
