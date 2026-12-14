"""SLA numbers come from stored import jobs in the requested window."""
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


def test_sla_report_counts_success_and_errors():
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
    now = timezone.now()
    ImportJob.objects.filter(pk=first.data["id"]).update(
        status=ImportJobStatus.FAILED,
        error_message="Missing summary api_token=super-secret",
        started_at=now - timedelta(seconds=4),
        finished_at=now,
    )
    ImportJob.objects.filter(pk=second.data["id"]).update(
        started_at=now - timedelta(seconds=2),
        finished_at=now,
    )
    report = client.get(f"/api/workspaces/{workspace.id}/sla/?window_days=7")
    assert report.status_code == 200
    assert report.data["window_days"] == 7
    assert report.data["dry_run"]["count"] == 2
    assert report.data["dry_run"]["succeeded"] == 1
    assert report.data["dry_run"]["failed"] == 1
    assert report.data["dry_run"]["success_rate"] == 0.5
    assert report.data["dry_run"]["avg_duration_seconds"] == 3.0
    assert report.data["publish"]["count"] == 0
    assert "super-secret" not in report.data["top_errors"][0]["message"]
    assert report.data["problem_templates"][0]["template_name"] == template.name
    assert report.data["problem_templates"][0]["failed"] == 1

    rejected = client.get(f"/api/workspaces/{workspace.id}/sla/?window_days=0")
    assert rejected.status_code == 400
    assert rejected.data["code"] == "VALIDATION_ERROR"
