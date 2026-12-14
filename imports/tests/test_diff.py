"""Diff estimates creates, updates and Jira request cost before publish."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_diff_counts_an_update_and_estimates_cost(monkeypatch):
    user = ActiveUserFactory(email="diff@example.com")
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
                    "rows": [["Story", "S-1", "Fix login"], ["Story", "S-2", "Add export"]],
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

    state = {"n": 0}

    def search_first(**kwargs):
        state["n"] += 1
        return "PROJ-1" if state["n"] == 1 else None

    monkeypatch.setattr("imports.services.diff.search_by_fingerprint", search_first)
    report = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/diff/")
    assert report.status_code == 200
    assert report.data["creates"] == 1
    assert report.data["updates"] == 1
    assert report.data["estimated_requests"] == 2
    assert report.data["estimated_seconds"] == 0.7
