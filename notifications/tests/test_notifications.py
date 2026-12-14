"""Publish completion writes an in-app notification and an email."""
import uuid

import pytest
from django.core import mail
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_publish_notifies_in_app_and_by_email(monkeypatch):
    user = ActiveUserFactory(email="notify@example.com")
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
    monkeypatch.setattr(
        "imports.services.publish.fetch_my_permissions",
        lambda **kwargs: {"CREATE_ISSUES": True, "EDIT_ISSUES": True},
    )
    monkeypatch.setattr("imports.services.publish.acquire_rate_limit", lambda **kwargs: None)
    monkeypatch.setattr("imports.services.publish.search_by_fingerprint", lambda **kwargs: None)
    monkeypatch.setattr("imports.services.duplicates.search_possible_duplicates", lambda **kwargs: [])
    monkeypatch.setattr(
        "imports.services.publish.post_issue",
        lambda **kwargs: {"id": "1", "key": "PROJ-1"},
    )
    monkeypatch.setattr("imports.services.publish.put_issue", lambda **kwargs: {})
    monkeypatch.setattr("imports.services.publish.add_issues_to_sprint", lambda **kwargs: {})
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    published = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/publish/")
    assert published.status_code == 202
    notes = client.get("/api/notifications/")
    assert notes.status_code == 200
    assert notes.data[0]["kind"] == "import_job.finished"
    publish_mail = [item for item in mail.outbox if item.subject.startswith("Publish")]
    assert len(publish_mail) == 1
    assert publish_mail[0].to == ["notify@example.com"]
    marked = client.post(f"/api/notifications/{notes.data[0]['id']}/read/")
    assert marked.status_code == 200
    remaining = client.get("/api/notifications/").data
    assert [item["kind"] for item in remaining] == ["import_job.dry_run.finished"]


def test_dry_run_notifies_when_it_finishes():
    user = ActiveUserFactory(email="dry-run@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    source_id = uuid.uuid4()
    template.source_type = "file"
    template.source_id = source_id
    template.save(update_fields=["source_type", "source_id"])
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
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/publish/",
    ).status_code == 200
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    assert dry.status_code == 202
    notes = client.get("/api/notifications/")
    assert notes.status_code == 200
    assert notes.data[0]["kind"] == "import_job.dry_run.finished"
    assert notes.data[0]["payload"]["status"] == "succeeded"
    assert mail.outbox[-1].subject.startswith("Dry-run")
    assert mail.outbox[-1].to == ["dry-run@example.com"]
