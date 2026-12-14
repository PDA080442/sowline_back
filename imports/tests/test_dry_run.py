"""Dry-run builds a publish plan without calling Jira."""
import uuid

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.models import WorkspaceMembership, WorkspaceRole
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def _rules():
    return {
        "rules": [
            {
                "client_key": "epic",
                "name": "Epic",
                "position": 0,
                "issue_type_id": "10000",
                "issue_type_name": "Epic",
                "key_column": "Key",
                "row_filter": {"column": "Type", "equals": "Epic"},
                "mappings": [
                    {"jira_field_key": "summary", "source_kind": "column", "config": {"column": "Summary"}},
                ],
            },
            {
                "client_key": "story",
                "name": "Story",
                "position": 1,
                "issue_type_id": "10001",
                "issue_type_name": "Story",
                "key_column": "Key",
                "parent_client_key": "epic",
                "parent_column": "Epic Key",
                "row_filter": {"column": "Type", "equals": "Story"},
                "mappings": [
                    {"jira_field_key": "summary", "source_kind": "column", "config": {"column": "Summary"}},
                ],
            },
        ],
    }


def test_dry_run_builds_parent_before_child_plan():
    user = ActiveUserFactory(email="dry-run@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    source_id = uuid.uuid4()
    template.source_type = "file"
    template.source_id = source_id
    template.save(update_fields=["source_type", "source_id", "updated_at"])
    client = APIClient()
    client.force_authenticate(user=user)
    rules_url = (
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/rules/"
    )
    assert client.put(rules_url, _rules(), format="json").status_code == 200
    assert client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/publish/",
    ).status_code == 200
    snapshot = SourceSnapshot.objects.create(
        workspace=workspace,
        source_type=PresetSourceType.FILE,
        source_id=source_id,
        is_active=True,
        data={
            "sheets": [
                {
                    "name": "Backlog",
                    "columns": [
                        {"name": "Type"},
                        {"name": "Key"},
                        {"name": "Epic Key"},
                        {"name": "Summary"},
                    ],
                    "rows": [
                        ["Story", "S-1", "E-1", "Fix login"],
                        ["Epic", "E-1", "", "Login epic"],
                        ["Bug", "B-1", "", "Nope"],
                    ],
                },
            ],
        },
        created_by=user,
    )
    response = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    assert response.status_code == status.HTTP_202_ACCEPTED
    assert response.data["status"] == "succeeded"
    assert response.data["snapshot_id"] == str(snapshot.id)
    assert response.data["summary"]["plan_items"] == 2
    assert response.data["summary"]["warnings"] >= 1

    plan = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{response.data['id']}/plan/")
    assert plan.status_code == 200
    assert [item["local_key"] for item in plan.data] == ["E-1", "S-1"]
    story = plan.data[1]
    assert story["parent_key"] == "E-1"
    assert story["parent_item_id"] == plan.data[0]["id"]
    assert story["fields"]["summary"] == "Fix login"
    assert story["depth"] == 1

    errors = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{response.data['id']}/errors/")
    assert any(item["code"] == "UNMATCHED_ROW" for item in errors.data)


def test_viewer_cannot_start_dry_run():
    owner = ActiveUserFactory(email="dry-owner@example.com")
    viewer = ActiveUserFactory(email="dry-viewer@example.com")
    workspace = create_workspace_with_owner(user=owner)
    WorkspaceMembership.objects.create(user=viewer, workspace=workspace, role=WorkspaceRole.VIEWER)
    template, version = create_template_with_draft(user=owner, workspace=workspace)
    make_version_publishable(template, version)
    client = APIClient()
    client.force_authenticate(user=owner)
    assert client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/publish/",
    ).status_code == 200
    viewer_client = APIClient()
    viewer_client.force_authenticate(user=viewer)
    response = viewer_client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id), "version_id": str(version.id)},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_empty_summary_is_a_row_error():
    user = ActiveUserFactory(email="dry-empty@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    source_id = uuid.uuid4()
    template.source_type = "file"
    template.source_id = source_id
    template.save(update_fields=["source_type", "source_id"])
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/publish/",
    ).status_code == 200
    SourceSnapshot.objects.create(
        workspace=workspace,
        source_type=PresetSourceType.FILE,
        source_id=source_id,
        is_active=True,
        data={
            "sheets": [
                {
                    "name": "Backlog",
                    "columns": [{"name": "Type"}, {"name": "Summary"}],
                    "rows": [["Story", ""]],
                },
            ],
        },
        created_by=user,
    )
    # default rule from make_version_publishable filters Type=Story and maps summary
    response = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    assert response.status_code == status.HTTP_202_ACCEPTED
    errors = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{response.data['id']}/errors/")
    assert any(item["code"] == "EMPTY_VALUE" and item["severity"] == "error" for item in errors.data)
