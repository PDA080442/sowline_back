"""Publish uses a mocked Jira client, retries, and idempotency keys."""
import uuid

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from jira.services.jira_client import JiraClientError
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def _ready_job(monkeypatch):
    user = ActiveUserFactory(email=f"publish-{uuid.uuid4().hex[:8]}@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    template.jira_connection.project_key = "PROJ"
    template.jira_connection.save(update_fields=["project_key", "updated_at"])
    source_id = uuid.uuid4()
    template.source_type = "file"
    template.source_id = source_id
    template.save(update_fields=["source_type", "source_id", "updated_at"])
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
                    "columns": [{"name": "Type"}, {"name": "Key"}, {"name": "Summary"}],
                    "rows": [
                        ["Story", "S-1", "Fix login"],
                        ["Story", "S-2", "Add export"],
                    ],
                },
            ],
        },
        created_by=user,
    )
    monkeypatch.setattr("imports.services.publish._sleep", lambda _seconds: None)
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    assert dry.status_code == 202
    assert dry.data["summary"]["plan_items"] == 2
    return client, workspace, dry.data["id"]


def test_publish_retries_then_reuses_binding(monkeypatch):
    client, workspace, dry_id = _ready_job(monkeypatch)
    calls = {"n": 0}

    def fake_post(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise JiraClientError("Jira server error.", 500)
        return {"id": str(1000 + calls["n"]), "key": f"PROJ-{calls['n']}"}

    monkeypatch.setattr("imports.services.publish.post_issue", fake_post)
    response = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{dry_id}/publish/")
    assert response.status_code == status.HTTP_202_ACCEPTED
    assert response.data["status"] == "succeeded"
    assert response.data["summary"]["created"] == 2
    assert response.data["summary"]["reused"] == 0
    assert calls["n"] == 3

    plan = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{response.data['id']}/plan/")
    keys = sorted(item["jira_issue_key"] for item in plan.data)
    assert keys == ["PROJ-2", "PROJ-3"]
    assert any(item["attempt_count"] == 2 for item in plan.data)

    again = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{dry_id}/publish/")
    assert again.status_code == 202
    assert again.data["summary"]["reused"] == 2
    assert calls["n"] == 3
