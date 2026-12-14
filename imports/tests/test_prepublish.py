"""Pre-publish permission check, empty required fields, and rate-limit wait."""
import uuid

import pytest
from django.core.cache import cache

from publishing.services.rate_limit import acquire
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_missing_create_permission_does_not_call_jira(monkeypatch):
    user = ActiveUserFactory(email="noperm@example.com")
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
        data={"sheets": [{"name": "S", "columns": [{"name": "Type"}, {"name": "Summary"}], "rows": [["Story", "Fix"]]}]},
        created_by=user,
    )
    calls = {"n": 0}
    monkeypatch.setattr(
        "imports.services.publish.fetch_my_permissions",
        lambda **kwargs: {"CREATE_ISSUES": False, "EDIT_ISSUES": False},
    )
    monkeypatch.setattr(
        "imports.services.publish.post_issue",
        lambda **kwargs: calls.__setitem__("n", calls["n"] + 1),
    )
    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    published = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/publish/")
    assert published.status_code == 202
    assert published.data["status"] == "failed"
    assert calls["n"] == 0


def test_rate_limit_waits_when_the_bucket_is_full(monkeypatch):
    slept = []

    def fake_sleep(seconds):
        slept.append(seconds)
        cache.clear()

    monkeypatch.setattr("publishing.services.rate_limit._sleep", fake_sleep)
    cache.clear()
    acquire(connection_id="conn", limit=1, window=0.5)
    acquire(connection_id="conn", limit=1, window=0.5)
    assert slept == [0.5]
