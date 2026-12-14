"""OpenAPI paths for import templates."""
import json

import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_openapi_schema_contains_import_template_paths(api_client):
    response = api_client.get(reverse("schema"), HTTP_ACCEPT="application/json")
    assert response.status_code == 200
    paths = json.loads(response.content).get("paths", {})
    assert "/api/workspaces/{workspace_id}/import-templates/" in paths
    assert "/api/workspaces/{workspace_id}/jira-connections/{connection_id}/field-hints/" in paths
    assert "/api/workspaces/{workspace_id}/lookup-tables/" in paths
    assert "/api/workspaces/{workspace_id}/transform-catalog/" in paths
    assert "/api/workspaces/{workspace_id}/import-templates/{id}/" in paths
    assert "/api/workspaces/{workspace_id}/import-templates/{id}/copy/" in paths
    assert "/api/workspaces/{workspace_id}/import-templates/{id}/versions/" in paths
    assert "/api/workspaces/{workspace_id}/import-templates/{id}/versions/{version_id}/publish/" in paths
    assert "/api/workspaces/{workspace_id}/import-templates/{id}/versions/{version_id}/rules/" in paths
    assert "/api/workspaces/{workspace_id}/import-templates/{id}/versions/{version_id}/validate/" in paths
