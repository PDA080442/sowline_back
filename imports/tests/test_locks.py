"""A second editor cannot take a template another user already locked."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from templates.tests.factories import create_template_with_draft
from tenants.models import WorkspaceMembership, WorkspaceRole
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_second_editor_is_blocked_by_a_template_lock():
    owner = ActiveUserFactory(email="lock-owner@example.com")
    editor = ActiveUserFactory(email="lock-editor@example.com")
    workspace = create_workspace_with_owner(user=owner)
    WorkspaceMembership.objects.create(user=editor, workspace=workspace, role=WorkspaceRole.EDITOR)
    template, _version = create_template_with_draft(user=owner, workspace=workspace)
    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)
    acquired = owner_client.post(
        f"/api/workspaces/{workspace.id}/locks/",
        {"target_type": "template", "target_id": str(template.id)},
        format="json",
    )
    assert acquired.status_code == status.HTTP_201_CREATED
    editor_client = APIClient()
    editor_client.force_authenticate(user=editor)
    blocked = editor_client.patch(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/",
        {"name": "Stolen"},
        format="json",
    )
    assert blocked.status_code == status.HTTP_409_CONFLICT
    assert blocked.data["code"] == "LOCKED"
    owner_client.delete(
        f"/api/workspaces/{workspace.id}/locks/",
        {"target_type": "template", "target_id": str(template.id)},
        format="json",
    )
    allowed = editor_client.patch(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/",
        {"name": "Shared rename"},
        format="json",
    )
    assert allowed.status_code == status.HTTP_200_OK
