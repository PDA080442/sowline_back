"""Transform catalog, lookup tables and pipeline execution."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from templates.services.transforms import apply_steps
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_apply_steps_trims_and_defaults():
    value, trace = apply_steps(
        [
            {"op": "column", "column": "Summary"},
            {"op": "normalize"},
            {"op": "default", "value": "Untitled"},
        ],
        {"Summary": "  Fix   login  "},
    )
    assert value == "Fix login"
    assert [step["op"] for step in trace] == ["column", "normalize", "default"]

    empty, _trace = apply_steps(
        [{"op": "column", "column": "Summary"}, {"op": "default", "value": "Untitled"}],
        {"Summary": "  "},
    )
    assert empty == "Untitled"


@pytest.fixture
def editor_client():
    user = ActiveUserFactory(email="editor-transforms@example.com")
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def test_lookup_table_and_pipeline_rule(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    created = client.post(
        f"/api/workspaces/{workspace.id}/lookup-tables/",
        {
            "name": "Priority map",
            "entries": [
                {"source_value": "P1", "target_value": "Highest"},
                {"source_value": "P2", "target_value": "High"},
            ],
        },
        format="json",
    )
    assert created.status_code == status.HTTP_201_CREATED
    table_id = created.data["id"]

    catalog = client.get(f"/api/workspaces/{workspace.id}/transform-catalog/")
    assert catalog.status_code == status.HTTP_200_OK
    assert any(item["op"] == "lookup" for item in catalog.data["transforms"])

    template, version = create_template_with_draft(user=user, workspace=workspace)
    metadata = make_version_publishable(template, version)
    from jira.models import JiraField

    JiraField.objects.create(
        metadata=metadata,
        jira_id="priority",
        key="priority",
        name="Priority",
        is_required=False,
        template_field_type="priority",
    )
    saved = client.put(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/rules/",
        {
            "rules": [
                {
                    "client_key": "story",
                    "name": "Story",
                    "issue_type_id": "10001",
                    "mappings": [
                        {
                            "jira_field_key": "summary",
                            "source_kind": "pipeline",
                            "config": {
                                "pipeline": [
                                    {"op": "column", "column": "Summary"},
                                    {"op": "trim"},
                                ],
                            },
                        },
                        {
                            "jira_field_key": "priority",
                            "source_kind": "pipeline",
                            "config": {
                                "pipeline": [
                                    {"op": "column", "column": "Priority"},
                                    {"op": "lookup", "lookup_table_id": table_id, "default": "Medium"},
                                ],
                            },
                        },
                    ],
                }
            ],
        },
        format="json",
    )
    assert saved.status_code == status.HTTP_200_OK
    priority = next(item for item in saved.data["rules"][0]["mappings"] if item["jira_field_key"] == "priority")
    assert priority["source_kind"] == "pipeline"

    value, _trace = apply_steps(
        priority["config"]["pipeline"],
        {"Priority": "P1"},
        {table_id: {"P1": "Highest", "P2": "High"}},
    )
    assert value == "Highest"


def test_unknown_transform_rejected(editor_client):
    client, user = editor_client
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    response = client.put(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/rules/",
        {
            "rules": [
                {
                    "client_key": "story",
                    "name": "Story",
                    "issue_type_id": "10001",
                    "mappings": [
                        {
                            "jira_field_key": "summary",
                            "source_kind": "pipeline",
                            "config": {"pipeline": [{"op": "nope"}]},
                        }
                    ],
                }
            ],
        },
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
