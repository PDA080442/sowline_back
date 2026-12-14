"""A failed Jira connection test notifies the user who ran it."""
import pytest
from django.core import mail
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from jira.services.jira_client import JiraAuthError
from jira.tests.factories import create_jira_connection
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_failed_connection_test_notifies(monkeypatch):
    user = ActiveUserFactory(email="jira-fail@example.com")
    workspace = create_workspace_with_owner(user=user)
    connection = create_jira_connection(workspace=workspace, user=user, name="Cloud")

    def fake_verify(**kwargs):
        raise JiraAuthError("Invalid credentials", 401)

    monkeypatch.setattr("jira.services.test.verify_credentials", fake_verify)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(f"/api/workspaces/{workspace.id}/jira-connections/{connection.id}/test/")
    assert response.status_code == 200
    assert response.data["status"] == "failed"
    notes = client.get("/api/notifications/")
    assert notes.data[0]["kind"] == "jira_connection.failed"
    assert notes.data[0]["payload"]["connection_id"] == str(connection.id)
    assert notes.data[0]["payload"]["http_status"] == 401
    assert "test-api-token" not in notes.data[0]["body"]
    assert mail.outbox[-1].to == ["jira-fail@example.com"]
