"""Workspace members can see queue depth and stuck or failed import jobs."""
import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from imports.models import ImportJob, ImportJobStatus
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_queue_report_lists_stuck_and_failed_jobs():
    user = ActiveUserFactory()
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
        data={"sheets": [{"name": "Backlog", "columns": [{"name": "Type"}, {"name": "Summary"}], "rows": [["Story", "Fix login"]]}]},
        created_by=user,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/publish/",
    ).status_code == 200
    first = client.post(f"/api/workspaces/{workspace.id}/import-jobs/", {"template_id": str(template.id)}, format="json")
    second = client.post(f"/api/workspaces/{workspace.id}/import-jobs/", {"template_id": str(template.id)}, format="json")
    assert first.status_code == 202
    ImportJob.objects.filter(pk=first.data["id"]).update(
        status=ImportJobStatus.FAILED,
        error_message="boom api_token=super-secret",
        finished_at=timezone.now(),
    )
    ImportJob.objects.filter(pk=second.data["id"]).update(
        status=ImportJobStatus.RUNNING,
        started_at=timezone.now() - timedelta(hours=1),
    )
    report = client.get(f"/api/workspaces/{workspace.id}/ops/queues/")
    assert report.status_code == 200
    assert report.data["queues"][0]["name"] == "celery"
    assert report.data["queues"][0]["detail"] == "eager"
    assert report.data["failed_jobs"][0]["job_id"] == first.data["id"]
    assert "super-secret" not in report.data["failed_jobs"][0]["error_message"]
    assert report.data["stuck_jobs"][0]["job_id"] == second.data["id"]

    outsider = APIClient()
    outsider.force_authenticate(user=ActiveUserFactory())
    missing = outsider.get(f"/api/workspaces/{workspace.id}/ops/queues/")
    assert missing.status_code == 404
