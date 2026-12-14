"""Row preview explain mode."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_preview_row_explains_column_and_skips_unmatched():
    user = ActiveUserFactory(email="preview@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    client = APIClient()
    client.force_authenticate(user=user)
    url = (
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}"
        f"/versions/{version.id}/preview-row/"
    )
    matched = client.post(url, {"row": {"Type": "Story", "Summary": "  Fix login"}}, format="json")
    assert matched.status_code == status.HTTP_200_OK
    assert matched.data["matched"] is True
    field = matched.data["rules"][0]["fields"][0]
    assert field["jira_field_key"] == "summary"
    assert field["value"] == "  Fix login"
    assert field["steps"][0]["op"] == "column"

    missed = client.post(url, {"row": {"Type": "Bug", "Summary": "Crash"}}, format="json")
    assert missed.status_code == status.HTTP_200_OK
    assert missed.data["matched"] is False
    assert missed.data["rules"] == []

    forced = client.post(
        url,
        {"row": {"Type": "Bug", "Summary": "Crash"}, "rule_id": str(version.rules.get().id)},
        format="json",
    )
    assert forced.data["matched"] is True
    assert forced.data["rules"][0]["fields"][0]["value"] == "Crash"
