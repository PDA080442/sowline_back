"""Migration assistant after Jira metadata changes."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from jira.models import JiraField
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_metadata_change_blocks_next_publish_until_confirmed():
    user = ActiveUserFactory(email="migration@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    metadata = make_version_publishable(template, version)
    client = APIClient()
    client.force_authenticate(user=user)
    base = f"/api/workspaces/{workspace.id}/import-templates/{template.id}"
    assert client.post(f"{base}/versions/{version.id}/publish/").status_code == 200

    JiraField.objects.create(
        metadata=metadata,
        jira_id="description",
        key="description",
        name="Description",
        is_required=True,
        template_field_type="textarea",
    )
    report = client.post(f"{base}/migration-report/")
    assert report.status_code == status.HTTP_200_OK
    assert report.data["publish_blocked"] is True
    assert any(item["code"] == "REQUIRED_CHANGED" for item in report.data["issues"])
    assert report.data["compatibility_status"] == "incompatible"

    created = client.post(f"{base}/versions/", {}, format="json")
    assert created.status_code == status.HTTP_201_CREATED
    second_id = created.data["id"]
    rules = {
        "rules": [
            {
                "client_key": "story",
                "name": "Story",
                "issue_type_id": "10001",
                "mappings": [
                    {"jira_field_key": "summary", "source_kind": "column", "config": {"column": "Summary"}},
                    {"jira_field_key": "description", "source_kind": "constant", "config": {"value": "Imported"}},
                ],
            }
        ]
    }
    assert client.put(f"{base}/versions/{second_id}/rules/", rules, format="json").status_code == 200
    blocked = client.post(f"{base}/versions/{second_id}/publish/")
    assert blocked.status_code == status.HTTP_400_BAD_REQUEST
    assert blocked.data["code"] == "MIGRATION_CONFIRMATION_REQUIRED"
    confirmed = client.post(
        f"{base}/versions/{second_id}/publish/",
        {"confirm_migration": True},
        format="json",
    )
    assert confirmed.status_code == status.HTTP_200_OK
    assert confirmed.data["status"] == "published"
