"""An existing account gets an in-app notice when invited. The accept link stays one email."""
import pytest
from django.core import mail
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from tenants.models import WorkspaceRole
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_invite_creates_in_app_notice_for_existing_user():
    owner = ActiveUserFactory(email="owner-invite@example.com")
    workspace = create_workspace_with_owner(user=owner, name="Invite WS")
    invitee = ActiveUserFactory(email="invitee-notice@example.com")
    client = APIClient()
    client.force_authenticate(user=owner)
    response = client.post(
        f"/api/workspaces/{workspace.id}/invites/",
        {"email": "invitee-notice@example.com", "role": WorkspaceRole.EDITOR},
        format="json",
    )
    assert response.status_code == 201
    assert len(mail.outbox) == 1
    invitee_client = APIClient()
    invitee_client.force_authenticate(user=invitee)
    notes = invitee_client.get("/api/notifications/")
    assert notes.data[0]["kind"] == "workspace.invite"
    assert notes.data[0]["payload"]["role"] == WorkspaceRole.EDITOR
    assert owner_notes_empty(client)


def owner_notes_empty(client):
    return client.get("/api/notifications/").data == []
