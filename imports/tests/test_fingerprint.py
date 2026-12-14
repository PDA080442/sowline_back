"""An existing Jira issue with the same fingerprint is updated, not duplicated."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_fingerprint_match_updates_existing_issue(monkeypatch):
    user = ActiveUserFactory(email="fingerprint@example.com")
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
                    "rows": [["Story", "S-1", "Fix login"]],
                },
            ],
        },
        created_by=user,
    )
    created = {"n": 0}
    updated = []

    monkeypatch.setattr("imports.services.publish.search_by_fingerprint", lambda **kwargs: "PROJ-9")
    monkeypatch.setattr(
        "imports.services.publish.post_issue",
        lambda **kwargs: created.__setitem__("n", created["n"] + 1),
    )

    def fake_put(**kwargs):
        updated.append(kwargs["issue_key"])
        return {"key": kwargs["issue_key"]}

    monkeypatch.setattr("imports.services.publish.put_issue", fake_put)
    monkeypatch.setattr("imports.services.publish.add_issues_to_sprint", lambda **kwargs: {})
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    published = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/publish/")
    assert published.status_code == 202
    assert created["n"] == 0
    assert updated[0] == "PROJ-9"
    plan = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{published.data['id']}/plan/")
    assert plan.data[0]["status"] == "updated"
    assert plan.data[0]["jira_issue_key"] == "PROJ-9"
