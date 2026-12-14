"""Publish strategies decide whether an existing fingerprint is created, updated or skipped."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from jira.services.jira_client import JiraClientError
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def _dry_run():
    user = ActiveUserFactory(email=f"strategy-{uuid.uuid4().hex[:6]}@example.com")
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
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    return client, workspace, dry.data["id"]


def test_create_strategy_skips_an_existing_fingerprint(monkeypatch):
    client, workspace, dry_id = _dry_run()
    monkeypatch.setattr("imports.services.publish.search_by_fingerprint", lambda **kwargs: "PROJ-1")
    monkeypatch.setattr("imports.services.publish.post_issue", lambda **kwargs: (_ for _ in ()).throw(AssertionError("create")))
    published = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/{dry_id}/publish/",
        {"strategy": "create"},
        format="json",
    )
    assert published.status_code == 202
    assert published.data["strategy"] == "create"
    assert published.data["summary"]["skipped"] == 1
    plan = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{published.data['id']}/plan/")
    assert plan.data[0]["status"] == "skipped"


def test_update_strategy_fails_when_nothing_matches(monkeypatch):
    client, workspace, dry_id = _dry_run()
    monkeypatch.setattr("imports.services.publish.search_by_fingerprint", lambda **kwargs: None)
    published = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/{dry_id}/publish/",
        {"strategy": "update"},
        format="json",
    )
    assert published.data["status"] == "failed"
    plan = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{published.data['id']}/plan/")
    assert "No existing Jira issue" in plan.data[0]["last_error"]


def test_ignore_conflicts_swallows_409(monkeypatch):
    client, workspace, dry_id = _dry_run()

    def boom(**kwargs):
        raise JiraClientError("Conflict.", 409)

    monkeypatch.setattr("imports.services.publish.post_issue", boom)
    published = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/{dry_id}/publish/",
        {"strategy": "ignore_conflicts"},
        format="json",
    )
    assert published.data["status"] == "succeeded"
    assert published.data["summary"]["skipped"] == 1
