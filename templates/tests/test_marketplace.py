"""Workspace template library."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.models import WorkspaceMembership, WorkspaceRole
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_share_list_and_fork():
    owner = ActiveUserFactory(email="library-owner@example.com")
    editor = ActiveUserFactory(email="library-editor@example.com")
    workspace = create_workspace_with_owner(user=owner)
    WorkspaceMembership.objects.create(user=editor, workspace=workspace, role=WorkspaceRole.EDITOR)
    template, version = create_template_with_draft(user=owner, workspace=workspace, name="Shared backlog")
    template.jira_connection.project_key = "PROJ"
    template.jira_connection.save(update_fields=["project_key", "updated_at"])
    make_version_publishable(template, version)
    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)
    publish = owner_client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/publish/",
    )
    assert publish.status_code == status.HTTP_200_OK

    editor_client = APIClient()
    editor_client.force_authenticate(user=editor)
    denied = editor_client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/share/",
        {"featured": True},
        format="json",
    )
    assert denied.status_code == status.HTTP_403_FORBIDDEN

    shared = owner_client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/share/",
        {"featured": True, "recommended": True},
        format="json",
    )
    assert shared.status_code == status.HTTP_200_OK
    assert shared.data["library_status"] == "shared"
    assert shared.data["is_featured"] is True
    assert shared.data["compatibility_status"] == "compatible"

    library = editor_client.get(
        f"/api/workspaces/{workspace.id}/template-library/",
        {"q": "Shared", "project_key": "PROJ"},
    )
    assert library.status_code == status.HTTP_200_OK
    assert len(library.data) == 1

    forked = editor_client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/fork/",
        {"name": "Team copy"},
        format="json",
    )
    assert forked.status_code == status.HTTP_201_CREATED
    assert forked.data["library_status"] == "private"
    assert forked.data["forked_from_id"] == str(template.id)
    assert forked.data["published_version_id"] is None
