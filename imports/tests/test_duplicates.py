"""Duplicate detection uses summary and issue type, not only the import fingerprint."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_block_duplicates_skips_a_summary_match(monkeypatch):
    user = ActiveUserFactory(email="dupes@example.com")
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
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    monkeypatch.setattr(
        "imports.services.duplicates.search_possible_duplicates",
        lambda **kwargs: [{"key": "PROJ-5", "summary": kwargs["summary"]}],
    )
    report = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/duplicates/")
    assert report.status_code == 200
    assert report.data["duplicate_count"] == 1
    assert report.data["items"][0]["matches"][0]["key"] == "PROJ-5"

    calls = {"n": 0}
    monkeypatch.setattr(
        "imports.services.publish.post_issue",
        lambda **kwargs: calls.__setitem__("n", calls["n"] + 1) or {"id": "1", "key": "PROJ-9"},
    )
    published = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/publish/",
        {"block_duplicates": True},
        format="json",
    )
    assert published.status_code == 202
    assert published.data["summary"]["skipped"] == 1
    assert calls["n"] == 0
    plan = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{published.data['id']}/plan/")
    assert plan.data[0]["status"] == "skipped"
    assert "PROJ-5" in plan.data[0]["duplicate_keys"]
