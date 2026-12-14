"""Workspace audit feed for critical actions."""
import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from audit.services.log_action import log_action
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_audit_feed_is_scoped_to_the_workspace():
    user = ActiveUserFactory(email="audit@example.com")
    workspace = create_workspace_with_owner(user=user)
    other = create_workspace_with_owner(name="Other audit")
    log_action(
        action="import_job.publish.requested",
        entity_type="import_job",
        entity_id="job-1",
        actor=user,
        payload={"workspace_id": str(workspace.id), "dry_run_job_id": "dry-1"},
    )
    log_action(
        action="workspace.create",
        entity_type="workspace",
        entity_id=str(other.id),
        actor=other.owner,
        payload={"workspace_id": str(other.id)},
    )
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get(
        f"/api/workspaces/{workspace.id}/audit-logs/",
        {"action": "import_job.publish.requested"},
    )
    assert response.status_code == 200
    assert len(response.data) == 1
    assert response.data[0]["entity_id"] == "job-1"
    assert response.data[0]["payload"]["dry_run_job_id"] == "dry-1"
