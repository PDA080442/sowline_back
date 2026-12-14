"""Failed imports raise a critical.failure notice without echoing secrets."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from imports.services.dry_run import mark_job_failed
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def _ready_client():
    user = ActiveUserFactory(email="critical@example.com")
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
                    "columns": [{"name": "Type"}, {"name": "Summary"}],
                    "rows": [["Story", "Fix login"]],
                },
            ],
        },
        created_by=user,
    )
    return client, workspace, template


def test_crashed_job_sends_critical_notice():
    client, workspace, template = _ready_client()
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    assert dry.status_code == 202
    mark_job_failed(dry.data["id"], "boom api_token=super-secret")
    notes = client.get("/api/notifications/").data
    assert notes[0]["kind"] == "critical.failure"
    assert "super-secret" not in notes[0]["body"]
    assert "super-secret" not in str(notes[0]["payload"])


def test_publish_without_permission_sends_critical_notice(monkeypatch):
    client, workspace, template = _ready_client()
    monkeypatch.setattr(
        "imports.services.publish.fetch_my_permissions",
        lambda **kwargs: {"CREATE_ISSUES": False},
    )
    monkeypatch.setattr("imports.services.publish.acquire_rate_limit", lambda **kwargs: None)
    monkeypatch.setattr("imports.services.duplicates.search_possible_duplicates", lambda **kwargs: [])
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    published = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/publish/")
    assert published.status_code == 202
    kinds = [item["kind"] for item in client.get("/api/notifications/").data]
    assert kinds[0] == "critical.failure"
    assert "import_job.finished" in kinds
