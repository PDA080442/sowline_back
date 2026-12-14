"""Run history lists jobs with the Jira keys they produced."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from imports.models import ImportJob, ImportJobKind, ImportJobStatus, ImportRow, PlanItemStatus, PublishPlanItem
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_history_filters_by_kind_and_returns_issue_keys():
    user = ActiveUserFactory(email="history@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    snapshot = SourceSnapshot.objects.create(
        workspace=workspace,
        source_type=PresetSourceType.FILE,
        source_id=uuid.uuid4(),
        is_active=True,
        data={"sheets": []},
        created_by=user,
    )
    dry = ImportJob.objects.create(
        workspace=workspace,
        template=template,
        template_version=version,
        snapshot=snapshot,
        kind=ImportJobKind.DRY_RUN,
        status=ImportJobStatus.SUCCEEDED,
        triggered_by=user,
        summary={"plan_items": 1},
    )
    publish = ImportJob.objects.create(
        workspace=workspace,
        template=template,
        template_version=version,
        snapshot=snapshot,
        kind=ImportJobKind.PUBLISH,
        status=ImportJobStatus.SUCCEEDED,
        triggered_by=user,
        source_job=dry,
        summary={"created": 1},
    )
    row = ImportRow.objects.create(job=publish, row_index=0, source_row={"Summary": "Fix"}, matched=True)
    PublishPlanItem.objects.create(
        job=publish,
        row=row,
        status=PlanItemStatus.CREATED,
        jira_issue_key="PROJ-7",
        local_key="S-1",
        issue_type_id="10001",
    )
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get(
        f"/api/workspaces/{workspace.id}/import-history/",
        {"kind": "publish", "status": "succeeded"},
    )
    assert response.status_code == 200
    assert len(response.data) == 1
    assert response.data[0]["issue_keys"] == ["PROJ-7"]
    assert response.data[0]["template_name"] == template.name
    assert response.data[0]["source_job_id"] == str(dry.id)
