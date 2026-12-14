"""Users can turn email and in-app notices off per kind."""
import pytest
from django.core import mail
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from notifications.services import notify
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_preferences_default_on_and_can_mute_a_kind():
    user = ActiveUserFactory(email="prefs@example.com")
    workspace = create_workspace_with_owner(user=user)
    client = APIClient()
    client.force_authenticate(user=user)
    listed = client.get("/api/notification-preferences/")
    assert listed.status_code == 200
    assert listed.data["email_enabled"] is True
    assert listed.data["kinds"]["import_job.dry_run.finished"] == {"email": True, "in_app": True}

    updated = client.put(
        "/api/notification-preferences/",
        {
            "kinds": {
                "import_job.dry_run.finished": {"email": False, "in_app": True},
            },
        },
        format="json",
    )
    assert updated.status_code == 200
    assert updated.data["kinds"]["critical.failure"]["email"] is True
    mail.outbox.clear()
    notify(
        user=user,
        workspace=workspace,
        kind="import_job.dry_run.finished",
        title="Dry-run succeeded",
        body="Dry-run finished.",
    )
    assert mail.outbox == []
    notes = client.get("/api/notifications/")
    assert notes.data[0]["kind"] == "import_job.dry_run.finished"

    client.put("/api/notification-preferences/", {"in_app_enabled": False, "email_enabled": False}, format="json")
    before = len(client.get("/api/notifications/").data)
    notify(
        user=user,
        workspace=workspace,
        kind="critical.failure",
        title="Import failed",
        body="Import job failed.",
    )
    assert len(client.get("/api/notifications/").data) == before
    assert mail.outbox == []


def test_unknown_kind_is_rejected():
    user = ActiveUserFactory()
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.put(
        "/api/notification-preferences/",
        {"kinds": {"not.a.kind": {"email": False}}},
        format="json",
    )
    assert response.status_code == 400
    assert response.data["code"] == "VALIDATION_ERROR"
