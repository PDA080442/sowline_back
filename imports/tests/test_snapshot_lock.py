"""Publish keeps the dry-run snapshot even if the source is refreshed later."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_publish_uses_dry_run_snapshot_when_source_drifts(monkeypatch):
    user = ActiveUserFactory(email="snapshot-lock@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    template.jira_connection.project_key = "PROJ"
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
    original = SourceSnapshot.objects.create(
        workspace=workspace,
        source_type=PresetSourceType.FILE,
        source_id=source_id,
        is_active=True,
        data={
            "sheets": [
                {
                    "name": "Backlog",
                    "columns": [{"name": "Type"}, {"name": "Key"}, {"name": "Summary"}],
                    "rows": [["Story", "S-1", "Original summary"]],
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
    assert dry.data["snapshot_id"] == str(original.id)
    original.is_active = False
    original.save(update_fields=["is_active"])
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
                    "rows": [["Story", "S-1", "Changed summary"]],
                },
            ],
        },
        created_by=user,
    )
    seen = {}

    def fake_post(**kwargs):
        seen["summary"] = kwargs["payload"]["fields"]["summary"]
        return {"id": "1", "key": "PROJ-1"}

    monkeypatch.setattr("imports.services.publish.post_issue", fake_post)
    monkeypatch.setattr("imports.services.publish.put_issue", lambda **kwargs: {"key": "PROJ-1"})
    monkeypatch.setattr("imports.services.publish.add_issues_to_sprint", lambda **kwargs: {})
    published = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/publish/")
    assert published.status_code == 202
    assert published.data["snapshot_id"] == str(original.id)
    assert published.data["summary"]["snapshot_drift"] is True
    assert seen["summary"] == "Original summary"
