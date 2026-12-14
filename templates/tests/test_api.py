"""API tests for import template versioning."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from audit.models import AuditLog
from jira.tests.factories import create_jira_connection
from templates.models import TemplateVersionStatus
from templates.tests.factories import add_rule, create_template_with_draft, make_version_publishable
from tenants.models import WorkspaceMembership, WorkspaceRole
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


@pytest.fixture
def editor_client():
    user = ActiveUserFactory(email="editor-templates@example.com")
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


@pytest.fixture
def viewer_client():
    user = ActiveUserFactory(email="viewer-templates@example.com")
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def _templates_url(workspace_id):
    return f"/api/workspaces/{workspace_id}/import-templates/"


def _detail_url(workspace_id, template_id):
    return f"/api/workspaces/{workspace_id}/import-templates/{template_id}/"


def _versions_url(workspace_id, template_id):
    return f"/api/workspaces/{workspace_id}/import-templates/{template_id}/versions/"


def test_create_template_opens_draft_v1(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    connection = create_jira_connection(workspace=workspace, user=user)
    response = client.post(
        _templates_url(workspace.id),
        {
            "name": "Sprint backlog",
            "description": "Planning sheet",
            "jira_connection_id": str(connection.id),
            "note": "first cut",
        },
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED
    body = response.data
    assert body["jira_project_key"] == connection.project_key
    assert body["published_version_id"] is None
    assert body["latest_version"]["version_number"] == 1
    assert body["latest_version"]["status"] == "draft"
    assert body["latest_version"]["note"] == "first cut"
    assert AuditLog.objects.filter(action="import_template.create", entity_id=body["id"]).exists()


def test_viewer_cannot_create_template(viewer_client):
    client, user = viewer_client
    workspace = create_workspace_with_owner()
    WorkspaceMembership.objects.create(user=user, workspace=workspace, role=WorkspaceRole.VIEWER)
    connection = create_jira_connection(workspace=workspace, user=workspace.owner)
    response = client.post(
        _templates_url(workspace.id),
        {"name": "Nope", "jira_connection_id": str(connection.id)},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.data["code"] == "FORBIDDEN"


def test_non_member_gets_404(editor_client):
    client, _user = editor_client
    workspace = create_workspace_with_owner()
    response = client.get(_templates_url(workspace.id))
    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_duplicate_name_rejected(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    connection = create_jira_connection(workspace=workspace, user=user)
    payload = {"name": "Same", "jira_connection_id": str(connection.id)}
    assert client.post(_templates_url(workspace.id), payload, format="json").status_code == 201
    dup = client.post(_templates_url(workspace.id), payload, format="json")
    assert dup.status_code == status.HTTP_400_BAD_REQUEST
    assert "name" in dup.data["fieldErrors"]


def test_publish_and_version_history(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    publish = client.post(f"{_versions_url(workspace.id, template.id)}{version.id}/publish/")
    assert publish.status_code == status.HTTP_200_OK
    assert publish.data["status"] == TemplateVersionStatus.PUBLISHED

    detail = client.get(_detail_url(workspace.id, template.id))
    assert detail.data["published_version_id"] == str(version.id)

    again = client.post(f"{_versions_url(workspace.id, template.id)}{version.id}/publish/")
    assert again.status_code == status.HTTP_400_BAD_REQUEST
    assert again.data["code"] == "VERSION_NOT_EDITABLE"

    created = client.post(_versions_url(workspace.id, template.id), {"note": "v2"}, format="json")
    assert created.status_code == status.HTTP_201_CREATED
    assert created.data["version_number"] == 2
    assert created.data["based_on_version_number"] == 1
    assert created.data["status"] == "draft"

    conflict = client.post(_versions_url(workspace.id, template.id), {}, format="json")
    assert conflict.status_code == status.HTTP_409_CONFLICT
    assert conflict.data["code"] == "DRAFT_EXISTS"

    history = client.get(_versions_url(workspace.id, template.id))
    assert history.status_code == status.HTTP_200_OK
    assert [item["version_number"] for item in history.data] == [2, 1]


def test_published_version_note_cannot_change(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    client.post(f"{_versions_url(workspace.id, template.id)}{version.id}/publish/")
    response = client.patch(
        f"{_versions_url(workspace.id, template.id)}{version.id}/",
        {"note": "too late"},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_connection_locked_after_publish(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    other = create_jira_connection(workspace=workspace, user=user, name="Other Jira")
    client.post(f"{_versions_url(workspace.id, template.id)}{version.id}/publish/")
    response = client.patch(
        _detail_url(workspace.id, template.id),
        {"jira_connection_id": str(other.id)},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "jira_connection_id" in response.data["fieldErrors"]


def test_copy_clones_rules_into_draft(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    parent = add_rule(version, name="Epic", position=0, issue_type_id="10000")
    add_rule(
        version,
        name="Story",
        position=1,
        issue_type_id="10001",
        parent=parent,
        parent_column="Epic Key",
    )
    make_version_publishable(template, version)
    client.post(f"{_versions_url(workspace.id, template.id)}{version.id}/publish/")
    response = client.post(
        f"{_detail_url(workspace.id, template.id)}copy/",
        {"name": "Sprint backlog copy"},
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["published_version_id"] is None
    version_id = response.data["latest_version"]["id"]
    detail = client.get(f"{_versions_url(workspace.id, response.data['id'])}{version_id}/")
    assert detail.status_code == status.HTTP_200_OK
    rules = detail.data["rules"]
    assert len(rules) == 2
    story = next(rule for rule in rules if rule["name"] == "Story")
    epic = next(rule for rule in rules if rule["name"] == "Epic")
    assert story["parent_rule_id"] == epic["id"]
    assert story["mappings"][0]["jira_field_key"] == "summary"


def test_foreign_connection_rejected(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    other_workspace = create_workspace_with_owner(name="Other")
    foreign = create_jira_connection(workspace=other_workspace, user=other_workspace.owner)
    response = client.post(
        _templates_url(workspace.id),
        {"name": "Bad", "jira_connection_id": str(foreign.id)},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_deactivate_hides_template_from_default_list(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, _version = create_template_with_draft(user=user, workspace=workspace)
    response = client.post(f"{_detail_url(workspace.id, template.id)}deactivate/")
    assert response.status_code == status.HTTP_200_OK
    assert response.data["is_active"] is False
    listing = client.get(_templates_url(workspace.id))
    assert listing.data == []
    including = client.get(_templates_url(workspace.id), {"include_inactive": "true"})
    assert len(including.data) == 1
