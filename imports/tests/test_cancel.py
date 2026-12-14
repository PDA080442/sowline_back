"""Cancel a queued job before it starts, and stop a running publish between items."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from imports.models import ImportJob
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_cancel_queued_job_before_it_runs(monkeypatch):
    user = ActiveUserFactory(email="cancel@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    source_id = uuid.uuid4()
    template.source_type = "file"
    template.source_id = source_id
    template.save(update_fields=["source_type", "source_id"])
    version.status = "published"
    version.save(update_fields=["status"])
    template.published_version = version
    template.save(update_fields=["published_version"])
    SourceSnapshot.objects.create(
        workspace=workspace,
        source_type=PresetSourceType.FILE,
        source_id=source_id,
        is_active=True,
        data={"sheets": [{"name": "S", "columns": [{"name": "Type"}, {"name": "Summary"}], "rows": [["Story", "Fix"]]}]},
        created_by=user,
    )

    class _Result:
        id = "not-started"

    monkeypatch.setattr("imports.tasks.run_import_job.delay", lambda *args, **kwargs: _Result())
    client = APIClient()
    client.force_authenticate(user=user)
    created = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    assert created.status_code == 202
    assert created.data["status"] == "queued"
    cancelled = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{created.data['id']}/cancel/")
    assert cancelled.status_code == 200
    assert cancelled.data["status"] == "cancelled"
    assert cancelled.data["progress_total"] == 0
    job = ImportJob.objects.get(pk=created.data["id"])
    from imports.services.dry_run import execute_dry_run

    execute_dry_run(str(job.id))
    job.refresh_from_db()
    assert job.status == "cancelled"
    assert job.rows.count() == 0
    progress = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{job.id}/progress/")
    assert progress.status_code == 200
    assert progress.data["status"] == "cancelled"
    assert progress.data["cancellable"] is False
    assert progress.data["percent"] == 100
