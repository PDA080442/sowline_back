"""Publish is refused outside the configured time window."""
from datetime import datetime, timezone as dt_timezone

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from core.exceptions import ApiError
from imports.models import PublishWindow
from imports.services.windows import assert_publish_allowed, rate_budget
from jira.tests.factories import create_jira_connection
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_closed_window_blocks_and_budget_comes_from_the_window():
    user = ActiveUserFactory(email="window@example.com")
    workspace = create_workspace_with_owner(user=user)
    connection = create_jira_connection(workspace=workspace, user=user, project_key="PROJ")
    PublishWindow.objects.create(
        workspace=workspace,
        connection=connection,
        timezone="UTC",
        days_of_week=[0, 1, 2, 3, 4],
        start_minute=9 * 60,
        end_minute=17 * 60,
        requests_per_window=3,
        window_seconds=2.5,
    )
    saturday = datetime(2026, 8, 15, 12, 0, tzinfo=dt_timezone.utc)  # Saturday
    with pytest.raises(ApiError) as caught:
        assert_publish_allowed(workspace=workspace, connection=connection, now=saturday)
    assert caught.value.default_code == "PUBLISH_WINDOW_CLOSED"
    assert caught.value.field_errors["window"]

    monday = datetime(2026, 8, 17, 10, 0, tzinfo=dt_timezone.utc)
    assert_publish_allowed(workspace=workspace, connection=connection, now=monday)
    assert rate_budget(connection) == (3, 2.5)


def test_create_window_api():
    user = ActiveUserFactory(email="window-api@example.com")
    workspace = create_workspace_with_owner(user=user)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(
        f"/api/workspaces/{workspace.id}/publish-windows/",
        {
            "timezone": "UTC",
            "days_of_week": [0, 1, 2, 3, 4],
            "start_minute": 540,
            "end_minute": 1020,
            "requests_per_window": 5,
            "window_seconds": 1,
        },
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["requests_per_window"] == 5
    listing = client.get(f"/api/workspaces/{workspace.id}/publish-windows/")
    assert len(listing.data) == 1
