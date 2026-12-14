"""Review workflow and version compare."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.models import WorkspaceMembership, WorkspaceRole
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def _version_url(workspace_id, template_id, version_id):
    return f"/api/workspaces/{workspace_id}/import-templates/{template_id}/versions/{version_id}"


def test_editor_submits_and_admin_approves():
    owner = ActiveUserFactory(email="owner-review@example.com")
    editor = ActiveUserFactory(email="editor-review@example.com")
    workspace = create_workspace_with_owner(user=owner)
    WorkspaceMembership.objects.create(user=editor, workspace=workspace, role=WorkspaceRole.EDITOR)
    template, version = create_template_with_draft(user=editor, workspace=workspace)
    make_version_publishable(template, version)

    editor_client = APIClient()
    editor_client.force_authenticate(user=editor)
    blocked = editor_client.post(f"{_version_url(workspace.id, template.id, version.id)}/publish/")
    assert blocked.status_code == status.HTTP_403_FORBIDDEN
    assert blocked.data["code"] == "PUBLISH_REQUIRES_REVIEW"

    submitted = editor_client.post(f"{_version_url(workspace.id, template.id, version.id)}/submit-review/")
    assert submitted.status_code == status.HTTP_200_OK
    assert submitted.data["status"] == "in_review"

    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)
    approved = owner_client.post(
        f"{_version_url(workspace.id, template.id, version.id)}/review/",
        {"decision": "approved", "comment": "Looks good"},
        format="json",
    )
    assert approved.status_code == status.HTTP_200_OK
    assert approved.data["status"] == "published"
    assert approved.data["review_decision"] == "approved"
    version.refresh_from_db()
    assert version.rules_snapshot["rules"][0]["name"] == "Story"

    comments = owner_client.get(f"{_version_url(workspace.id, template.id, version.id)}/comments/")
    assert comments.status_code == status.HTTP_200_OK
    assert comments.data[0]["body"] == "Looks good"


def test_reject_returns_draft_and_requires_comment():
    owner = ActiveUserFactory(email="owner-reject@example.com")
    workspace = create_workspace_with_owner(user=owner)
    template, version = create_template_with_draft(user=owner, workspace=workspace)
    make_version_publishable(template, version)
    client = APIClient()
    client.force_authenticate(user=owner)
    client.post(f"{_version_url(workspace.id, template.id, version.id)}/submit-review/")
    missing = client.post(
        f"{_version_url(workspace.id, template.id, version.id)}/review/",
        {"decision": "rejected", "comment": ""},
        format="json",
    )
    assert missing.status_code == status.HTTP_400_BAD_REQUEST
    rejected = client.post(
        f"{_version_url(workspace.id, template.id, version.id)}/review/",
        {"decision": "rejected", "comment": "Map description too."},
        format="json",
    )
    assert rejected.status_code == status.HTTP_200_OK
    assert rejected.data["status"] == "draft"


def test_compare_detects_mapping_change():
    owner = ActiveUserFactory(email="owner-compare@example.com")
    workspace = create_workspace_with_owner(user=owner)
    template, version = create_template_with_draft(user=owner, workspace=workspace)
    make_version_publishable(template, version)
    client = APIClient()
    client.force_authenticate(user=owner)
    assert client.post(f"{_version_url(workspace.id, template.id, version.id)}/publish/").status_code == 200
    created = client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/",
        {},
        format="json",
    )
    assert created.status_code == status.HTTP_201_CREATED
    second_id = created.data["id"]
    client.put(
        f"{_version_url(workspace.id, template.id, second_id)}/rules/",
        {
            "rules": [
                {
                    "client_key": "story",
                    "name": "Story",
                    "issue_type_id": "10001",
                    "mappings": [
                        {
                            "jira_field_key": "summary",
                            "source_kind": "constant",
                            "config": {"value": "Imported"},
                        }
                    ],
                }
            ],
        },
        format="json",
    )
    report = client.get(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/compare/",
        {"left": str(version.id), "right": second_id},
    )
    assert report.status_code == status.HTTP_200_OK
    assert report.data["changed_rules"][0]["name"] == "Story"
    assert "mappings.summary" in report.data["changed_rules"][0]["fields"]
