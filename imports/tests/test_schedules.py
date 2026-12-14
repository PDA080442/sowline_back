"""Scheduled and source-triggered dry-runs."""
import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.tests.factories import ActiveUserFactory
from imports.models import ImportJobTrigger, ImportSchedule, ScheduleTrigger
from imports.schedules import on_source_refreshed, run_due_schedules
from sources.models import PresetSourceType, SourceSnapshot
from templates.models import TemplateVersionStatus
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def _published_template(user, workspace):
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    source_id = uuid.uuid4()
    template.source_type = "file"
    template.source_id = source_id
    template.save(update_fields=["source_type", "source_id"])
    version.status = TemplateVersionStatus.PUBLISHED
    version.save(update_fields=["status", "updated_at"])
    template.published_version = version
    template.save(update_fields=["published_version", "updated_at"])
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
    return template, source_id


def test_due_interval_schedule_starts_a_dry_run():
    user = ActiveUserFactory(email="schedule@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, _source = _published_template(user, workspace)
    ImportSchedule.objects.create(
        workspace=workspace,
        template=template,
        trigger=ScheduleTrigger.INTERVAL,
        interval_minutes=30,
        next_run_at=timezone.now() - timedelta(minutes=1),
        created_by=user,
    )
    assert run_due_schedules() == 1
    job = template.import_jobs.get()
    assert job.trigger == ImportJobTrigger.SCHEDULE
    assert job.status == "succeeded"


def test_source_refresh_starts_a_matching_schedule():
    user = ActiveUserFactory(email="source-trigger@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, source_id = _published_template(user, workspace)
    ImportSchedule.objects.create(
        workspace=workspace,
        template=template,
        trigger=ScheduleTrigger.SOURCE_UPDATE,
        created_by=user,
    )
    assert on_source_refreshed(source_type="file", source_id=source_id) == 1
    assert template.import_jobs.get().trigger == ImportJobTrigger.SOURCE_UPDATE
