"""Field coverage report."""
import uuid

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_coverage_flags_empty_required_values_on_snapshot():
    user = ActiveUserFactory(email="coverage@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    source_id = uuid.uuid4()
    template.source_type = "file"
    template.source_id = source_id
    template.save(update_fields=["source_type", "source_id", "updated_at"])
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
                    "rows": [
                        ["Story", "Fix login"],
                        ["Story", ""],
                        ["Bug", "Ignored"],
                    ],
                }
            ]
        },
        created_by=user,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/coverage/",
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.data["mode"] == "snapshot"
    assert response.data["row_count"] == 3
    story = response.data["issue_types"][0]
    assert story["matched_rows"] == 2
    summary = next(item for item in story["required_fields"] if item["key"] == "summary")
    assert summary["mapped"] is True
    assert summary["filled_count"] == 1
    assert summary["empty_count"] == 1
