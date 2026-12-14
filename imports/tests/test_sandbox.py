"""Sandbox publish sends issues to a different Jira project key."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_sandbox_publish_uses_the_sandbox_project(monkeypatch):
    user = ActiveUserFactory(email="sandbox@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    template.jira_connection.project_key = "PROD"
    template.jira_connection.save(update_fields=["project_key", "updated_at"])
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
                    "rows": [["Story", "Fix login"]],
                },
            ],
        },
        created_by=user,
    )
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    seen = {}

    def fake_post(**kwargs):
        seen["project"] = kwargs["payload"]["fields"]["project"]["key"]
        return {"id": "1", "key": "SANDBOX-1"}

    monkeypatch.setattr("imports.services.publish.post_issue", fake_post)
    monkeypatch.setattr("imports.services.publish.put_issue", lambda **kwargs: {})
    monkeypatch.setattr("imports.services.publish.add_issues_to_sprint", lambda **kwargs: {})
    published = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/publish/",
        {"sandbox_project_key": "sandbox"},
        format="json",
    )
    assert published.status_code == 202
    assert published.data["sandbox_project_key"] == "SANDBOX"
    assert published.data["summary"]["sandbox_project_key"] == "SANDBOX"
    assert seen["project"] == "SANDBOX"
