"""Discussion comments on a template."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from templates.tests.factories import create_template_with_draft
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_editor_can_comment_on_a_template():
    user = ActiveUserFactory(email="comment@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, _version = create_template_with_draft(user=user, workspace=workspace)
    client = APIClient()
    client.force_authenticate(user=user)
    created = client.post(
        f"/api/workspaces/{workspace.id}/comments/",
        {"target_type": "template", "target_id": str(template.id), "body": "Check the epic rule."},
        format="json",
    )
    assert created.status_code == status.HTTP_201_CREATED
    listing = client.get(
        f"/api/workspaces/{workspace.id}/comments/",
        {"target_type": "template", "target_id": str(template.id)},
    )
    assert listing.status_code == 200
    assert listing.data[0]["body"] == "Check the epic rule."
