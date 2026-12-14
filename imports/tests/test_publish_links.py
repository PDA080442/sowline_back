"""Creates parents before children, then links parent, epic and sprint."""
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.tests.factories import ActiveUserFactory
from sources.models import PresetSourceType, SourceSnapshot
from templates.tests.factories import create_template_with_draft, make_version_publishable
from tenants.tests.factories import create_workspace_with_owner

pytestmark = pytest.mark.django_db


def test_publish_creates_parent_before_child_then_links(monkeypatch):
    user = ActiveUserFactory(email="links@example.com")
    workspace = create_workspace_with_owner(user=user)
    template, version = create_template_with_draft(user=user, workspace=workspace)
    make_version_publishable(template, version)
    template.jira_connection.project_key = "PROJ"
    template.jira_connection.save(update_fields=["project_key", "updated_at"])
    source_id = uuid.uuid4()
    template.source_type = "file"
    template.source_id = source_id
    template.save(update_fields=["source_type", "source_id", "updated_at"])
    client = APIClient()
    client.force_authenticate(user=user)
    rules = {
        "rules": [
            {
                "client_key": "epic",
                "name": "Epic",
                "position": 0,
                "issue_type_id": "10000",
                "issue_type_name": "Epic",
                "key_column": "Key",
                "row_filter": {"column": "Type", "equals": "Epic"},
                "mappings": [
                    {"jira_field_key": "summary", "source_kind": "column", "config": {"column": "Summary"}},
                ],
            },
            {
                "client_key": "story",
                "name": "Story",
                "position": 1,
                "issue_type_id": "10001",
                "key_column": "Key",
                "parent_client_key": "epic",
                "parent_column": "Epic Key",
                "row_filter": {"column": "Type", "equals": "Story"},
                "mappings": [
                    {"jira_field_key": "summary", "source_kind": "column", "config": {"column": "Summary"}},
                    {"jira_field_key": "sprint", "source_kind": "constant", "config": {"value": "101"}},
                ],
            },
        ],
    }
    rules_url = f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/rules/"
    assert client.put(rules_url, rules, format="json").status_code == 200
    from jira.models import JiraField

    JiraField.objects.create(
        metadata=template.jira_connection.project_metadata,
        jira_id="sprint",
        key="sprint",
        name="Sprint",
        is_required=False,
        template_field_type="sprint",
    )
    assert client.post(
        f"/api/workspaces/{workspace.id}/import-templates/{template.id}/versions/{version.id}/publish/",
    ).status_code == 200
    SourceSnapshot.objects.create(
        workspace=workspace,
        source_type=PresetSourceType.FILE,
        source_id=source_id,
        is_active=True,
        data={
            "sheets": [
                {
                    "name": "Backlog",
                    "columns": [
                        {"name": "Type"},
                        {"name": "Key"},
                        {"name": "Epic Key"},
                        {"name": "Summary"},
                    ],
                    "rows": [
                        ["Story", "S-1", "E-1", "Fix login"],
                        ["Epic", "E-1", "", "Login epic"],
                    ],
                },
            ],
        },
        created_by=user,
    )
    events = []
    delays = []

    def fake_post(**kwargs):
        summary = kwargs["payload"]["fields"]["summary"]
        key = "PROJ-1" if summary == "Login epic" else "PROJ-2"
        events.append(("create", key))
        return {"id": key, "key": key}

    def fake_put(**kwargs):
        if events and events[-1][0] == "put-fail":
            pass
        events.append(("link", kwargs["issue_key"], kwargs["fields"]))
        return {"key": kwargs["issue_key"]}

    def fake_sprint(**kwargs):
        events.append(("sprint", kwargs["sprint_id"], kwargs["issue_keys"]))
        return {}

    monkeypatch.setattr("imports.services.publish.post_issue", fake_post)
    monkeypatch.setattr("imports.services.publish.put_issue", fake_put)
    monkeypatch.setattr("imports.services.publish.add_issues_to_sprint", fake_sprint)
    monkeypatch.setattr("imports.services.publish._sleep", lambda seconds: delays.append(seconds))

    dry = client.post(
        f"/api/workspaces/{workspace.id}/import-jobs/",
        {"template_id": str(template.id)},
        format="json",
    )
    assert dry.status_code == 202
    published = client.post(f"/api/workspaces/{workspace.id}/import-jobs/{dry.data['id']}/publish/")
    assert published.status_code == 202
    assert [event[0] for event in events[:2]] == ["create", "create"]
    assert events[0][1] == "PROJ-1"
    assert events[1][1] == "PROJ-2"
    link = next(event for event in events if event[0] == "link")
    assert link[1] == "PROJ-2"
    assert link[2]["parent"]["key"] == "PROJ-1"
    assert link[2]["epic"]["key"] == "PROJ-1"
    sprint = next(event for event in events if event[0] == "sprint")
    assert sprint[1] == "101"
    assert sprint[2] == ["PROJ-2"]
    plan = client.get(f"/api/workspaces/{workspace.id}/import-jobs/{published.data['id']}/plan/")
    story = next(item for item in plan.data if item["local_key"] == "S-1")
    assert story["link_status"] == "linked"
    assert story["jira_issue_key"] == "PROJ-2"
