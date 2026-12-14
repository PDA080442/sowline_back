"""Jira issue create calls. Tests must mock `post_issue`; nothing here runs in unit tests."""
from typing import Any

import httpx

from jira.services.jira_client import JiraClientError, _handle_response


def post_issue(*, base_url: str, email: str, api_token: str, payload: dict[str, Any]) -> dict:
    """POST /rest/api/3/issue. Callers retry 429 and 5xx."""
    url = f"{base_url.rstrip('/')}/rest/api/3/issue"
    with httpx.Client(timeout=15.0) as client:
        response = client.post(url, auth=(email, api_token), json=payload)
    if response.status_code == 429:
        raise JiraClientError("Jira rate limit exceeded.", 429)
    _handle_response(response)
    data = response.json()
    return {"id": str(data.get("id", "")), "key": str(data.get("key", ""))}


def build_create_payload(*, project_key: str, issue_type_id: str, fields: dict) -> dict:
    body = {
        "fields": {
            "project": {"key": project_key},
            "issuetype": {"id": issue_type_id},
        },
    }
    for key, value in fields.items():
        if key in {"project", "issuetype"}:
            continue
        if key == "summary":
            body["fields"]["summary"] = value
        elif key == "description":
            body["fields"]["description"] = {
                "type": "doc",
                "version": 1,
                "content": [
                    {"type": "paragraph", "content": [{"type": "text", "text": str(value)}]},
                ],
            }
        else:
            body["fields"][key] = value
    return body
