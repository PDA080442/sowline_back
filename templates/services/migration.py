"""Detect templates broken by a later Jira metadata sync."""
from rest_framework import status

from accounts.models import User
from core.exceptions import ApiError
from jira.models import JiraProjectMetadata
from templates.models import CompatibilityStatus, ImportTemplate
from templates.services.access import require_member
from templates.services.validation import UNSUPPORTED_FIELD_TYPES


def build_metadata_snapshot(template: ImportTemplate) -> dict:
    try:
        metadata = template.jira_connection.project_metadata
    except JiraProjectMetadata.DoesNotExist:
        return {}
    return {
        "project_key": metadata.project_key,
        "issue_types": [
            {
                "jira_id": item.jira_id,
                "name": item.name,
                "is_subtask": item.is_subtask,
            }
            for item in metadata.issue_types.all()
        ],
        "fields": [
            {
                "key": item.key,
                "jira_id": item.jira_id,
                "name": item.name,
                "is_required": item.is_required,
                "template_field_type": item.template_field_type,
            }
            for item in metadata.fields.all()
        ],
    }


def _mapped_usage(version) -> tuple[set[str], set[str]]:
    rules = (version.rules_snapshot or {}).get("rules") or []
    issue_types = set()
    fields = set()
    for rule in rules:
        if rule.get("issue_type_id"):
            issue_types.add(rule["issue_type_id"])
        for mapping in rule.get("mappings") or []:
            if mapping.get("jira_field_key"):
                fields.add(mapping["jira_field_key"])
    return issue_types, fields


def _issue(code: str, message: str, severity: str = "critical", **extra) -> dict:
    payload = {"code": code, "message": message, "severity": severity}
    payload.update(extra)
    return payload


def build_migration_report(template: ImportTemplate) -> dict:
    version = template.published_version
    stored = (version.metadata_snapshot if version else None) or {}
    current = build_metadata_snapshot(template)
    issues = []
    if version is None or not stored:
        return {
            "template_id": str(template.id),
            "published_version_id": str(version.id) if version else None,
            "publish_blocked": False,
            "compatibility_status": template.compatibility_status,
            "issues": issues,
        }
    used_types, used_fields = _mapped_usage(version)
    current_types = {item["jira_id"]: item for item in current.get("issue_types") or []}
    stored_types = {item["jira_id"]: item for item in stored.get("issue_types") or []}
    current_fields = {item["key"]: item for item in current.get("fields") or []}
    stored_fields = {item["key"]: item for item in stored.get("fields") or []}

    for issue_type_id in sorted(used_types):
        if issue_type_id not in current_types:
            name = (stored_types.get(issue_type_id) or {}).get("name") or issue_type_id
            issues.append(
                _issue(
                    "MISSING_ISSUE_TYPE",
                    f"Issue type '{name}' used by the published template is no longer in Jira.",
                    issue_type_id=issue_type_id,
                ),
            )
    for key in sorted(used_fields):
        current_field = current_fields.get(key)
        stored_field = stored_fields.get(key)
        if current_field is None:
            issues.append(
                _issue(
                    "REMOVED_FIELD",
                    f"Mapped field '{key}' was removed from the Jira project.",
                    field=key,
                ),
            )
            continue
        if stored_field and stored_field.get("jira_id") and stored_field.get("jira_id") != current_field.get("jira_id"):
            issues.append(
                _issue(
                    "FIELD_ID_CONFLICT",
                    f"Field '{key}' changed Jira id from {stored_field.get('jira_id')} to {current_field.get('jira_id')}.",
                    field=key,
                ),
            )
        if current_field.get("template_field_type") in UNSUPPORTED_FIELD_TYPES:
            issues.append(
                _issue(
                    "UNSUPPORTED_TYPE",
                    f"Field '{key}' is now an unsupported type '{current_field.get('template_field_type')}'.",
                    field=key,
                ),
            )
    for key, field in current_fields.items():
        stored_field = stored_fields.get(key)
        if field.get("is_required") and not (stored_field or {}).get("is_required") and key not in used_fields:
            issues.append(
                _issue(
                    "REQUIRED_CHANGED",
                    f"Field '{key}' is now required and the published template does not map it.",
                    field=key,
                ),
            )
    blocked = any(item["severity"] == "critical" for item in issues)
    template.compatibility_status = (
        CompatibilityStatus.INCOMPATIBLE if blocked else CompatibilityStatus.COMPATIBLE
    )
    template.save(update_fields=["compatibility_status", "updated_at"])
    return {
        "template_id": str(template.id),
        "published_version_id": str(version.id),
        "publish_blocked": blocked,
        "compatibility_status": template.compatibility_status,
        "issues": issues,
    }


def migration_report(*, template: ImportTemplate, user: User) -> dict:
    require_member(workspace_id=template.workspace_id, user=user)
    if template.published_version_id is None:
        raise ApiError(
            detail="Publish a version before running the migration assistant.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return build_migration_report(template)


def ensure_migration_confirmed(*, template: ImportTemplate, confirm: bool) -> None:
    """Block a new publish while the published version is incompatible, unless confirmed."""
    if template.published_version_id is None:
        return
    if not (template.published_version.metadata_snapshot or {}):
        return
    report = build_migration_report(template)
    if report["publish_blocked"] and not confirm:
        raise ApiError(
            detail="Jira metadata changed. Confirm the migration before publishing again.",
            code="MIGRATION_CONFIRMATION_REQUIRED",
            field_errors={
                "confirm_migration": [item["message"] for item in report["issues"]],
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )
