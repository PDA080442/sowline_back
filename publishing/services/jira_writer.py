"""Jira issue create calls. Tests must mock `post_issue`; nothing here runs in unit tests."""
from typing import Any

import httpx

from jira.services.jira_client import JiraClientError, _handle_response


def fetch_my_permissions(*, base_url: str, email: str, api_token: str, project_key: str) -> dict[str, bool]:
    """GET /rest/api/3/mypermissions. Tests mock this; it is not called against a live Jira."""
    url = f"{base_url.rstrip('/')}/rest/api/3/mypermissions"
    with httpx.Client(timeout=15.0) as client:
        response = client.get(
            url,
            auth=(email, api_token),
            params={"projectKey": project_key, "permissions": "CREATE_ISSUES,EDIT_ISSUES"},
        )
    if response.status_code == 429:
        raise JiraClientError("Jira rate limit exceeded.", 429)
    _handle_response(response)
    permissions = response.json().get("permissions") or {}
    return {
        name: bool((permissions.get(name) or {}).get("havePermission"))
        for name in ("CREATE_ISSUES", "EDIT_ISSUES")
    }


def search_possible_duplicates(
    *,
    base_url: str,
    email: str,
    api_token: str,
    project_key: str,
    issue_type_id: str,
    summary: str,
) -> list[dict]:
    """Issues with the same summary and issue type that are not fingerprint matches."""
    url = f"{base_url.rstrip('/')}/rest/api/3/search/jql"
    safe_summary = summary.replace('"', '\\"')
    jql = (
        f'project = "{project_key}" AND issuetype = {issue_type_id} '
        f'AND summary ~ "\\"{safe_summary}\\""'
    )
    with httpx.Client(timeout=15.0) as client:
        response = client.post(
            url,
            auth=(email, api_token),
            json={"jql": jql, "maxResults": 5, "fields": ["summary", "issuetype"]},
        )
    if response.status_code == 429:
        raise JiraClientError("Jira rate limit exceeded.", 429)
    _handle_response(response)
    found = []
    for issue in response.json().get("issues") or []:
        key = str(issue.get("key") or "")
        if key:
            found.append({"key": key, "summary": summary})
    return found


def search_by_fingerprint(
    *,
    base_url: str,
    email: str,
    api_token: str,
    project_key: str,
    fingerprint: str,
) -> str | None:
    """Find an issue already tagged with this import fingerprint. Tests mock this."""
    label = f"sowline-{fingerprint[:16]}"
    url = f"{base_url.rstrip('/')}/rest/api/3/search/jql"
    jql = f'project = "{project_key}" AND labels = "{label}"'
    with httpx.Client(timeout=15.0) as client:
        response = client.post(url, auth=(email, api_token), json={"jql": jql, "maxResults": 1, "fields": ["key"]})
    if response.status_code == 429:
        raise JiraClientError("Jira rate limit exceeded.", 429)
    _handle_response(response)
    issues = response.json().get("issues") or []
    if not issues:
        return None
    return str(issues[0].get("key") or "") or None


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


def put_issue(*, base_url: str, email: str, api_token: str, issue_key: str, fields: dict[str, Any]) -> dict:
    """PUT /rest/api/3/issue/{key} to set parent or other fields after create."""
    url = f"{base_url.rstrip('/')}/rest/api/3/issue/{issue_key}"
    with httpx.Client(timeout=15.0) as client:
        response = client.put(url, auth=(email, api_token), json={"fields": fields})
    if response.status_code == 429:
        raise JiraClientError("Jira rate limit exceeded.", 429)
    _handle_response(response)
    return {"key": issue_key}


def add_issues_to_sprint(*, base_url: str, email: str, api_token: str, sprint_id: str, issue_keys: list[str]) -> dict:
    """POST /rest/agile/1.0/sprint/{id}/issue."""
    url = f"{base_url.rstrip('/')}/rest/agile/1.0/sprint/{sprint_id}/issue"
    with httpx.Client(timeout=15.0) as client:
        response = client.post(url, auth=(email, api_token), json={"issues": issue_keys})
    if response.status_code == 429:
        raise JiraClientError("Jira rate limit exceeded.", 429)
    _handle_response(response)
    return {"sprint_id": sprint_id, "issues": issue_keys}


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
