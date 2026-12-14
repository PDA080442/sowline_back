"""Field coverage and template quality diagnostics."""
from accounts.models import User
from templates.models import TemplateVersion
from templates.services.access import require_member
from templates.services.preview import preview_row
from templates.services.validation import _load_metadata


def _rows_from_snapshot(template) -> list[dict]:
    if not template.source_type or not template.source_id:
        return []
    from sources.services.snapshots import get_active_snapshot

    snapshot = get_active_snapshot(source_type=template.source_type, source_id=template.source_id)
    if snapshot is None:
        return []
    rows = []
    for sheet in (snapshot.data or {}).get("sheets") or []:
        columns = sheet.get("columns") or []
        names = []
        for column in columns:
            if isinstance(column, dict):
                names.append(str(column.get("name") or ""))
            else:
                names.append(str(column))
        for raw in sheet.get("rows") or []:
            if isinstance(raw, dict):
                rows.append({str(key): value for key, value in raw.items()})
            elif isinstance(raw, list):
                rows.append({names[index]: raw[index] if index < len(raw) else "" for index in range(len(names))})
    return rows


def field_coverage(*, version: TemplateVersion, user: User) -> dict:
    require_member(workspace_id=version.template.workspace_id, user=user)
    metadata = _load_metadata(version)
    required_keys = []
    if metadata is not None:
        required_keys = sorted(field.key for field in metadata.fields.all() if field.is_required)
    rows = _rows_from_snapshot(version.template)
    rules = list(version.rules.prefetch_related("mappings"))
    issue_types = []
    high_risk = []
    unused = []
    for rule in rules:
        mapped = {mapping.jira_field_key: mapping for mapping in rule.mappings.all()}
        required_report = []
        for key in required_keys:
            required_report.append({"key": key, "mapped": key in mapped, "empty_count": 0, "filled_count": 0})
            if key not in mapped:
                high_risk.append(
                    {
                        "code": "REQUIRED_UNMAPPED",
                        "message": f"Rule '{rule.name}' does not map required field '{key}'.",
                        "rule_id": str(rule.id),
                        "field": key,
                    },
                )
        for mapping in rule.mappings.all():
            if mapping.source_kind in {"constant", "default"}:
                high_risk.append(
                    {
                        "code": "CONSTANT_FALLBACK",
                        "message": f"Field '{mapping.jira_field_key}' on '{rule.name}' uses a constant or default.",
                        "rule_id": str(rule.id),
                        "field": mapping.jira_field_key,
                    },
                )
        matched_rows = 0
        nonempty = {mapping.jira_field_key: 0 for mapping in rule.mappings.all()}
        for row in rows:
            preview = preview_row(version=version, user=user, row=row)
            rule_preview = next((item for item in preview["rules"] if item["rule_id"] == str(rule.id)), None)
            if rule_preview is None:
                continue
            matched_rows += 1
            for field in rule_preview["fields"]:
                bucket = next((item for item in required_report if item["key"] == field["jira_field_key"]), None)
                if str(field["value"]).strip():
                    nonempty[field["jira_field_key"]] = nonempty.get(field["jira_field_key"], 0) + 1
                    if bucket is not None:
                        bucket["filled_count"] += 1
                elif bucket is not None:
                    bucket["empty_count"] += 1
        if rows and matched_rows == 0:
            high_risk.append(
                {
                    "code": "NEVER_MATCHED",
                    "message": f"Rule '{rule.name}' did not match any snapshot row.",
                    "rule_id": str(rule.id),
                    "field": None,
                },
            )
        for key, count in nonempty.items():
            if rows and matched_rows and count == 0:
                unused.append({"rule_id": str(rule.id), "jira_field_key": key})
                if key in required_keys:
                    high_risk.append(
                        {
                            "code": "ALWAYS_EMPTY",
                            "message": f"Required field '{key}' on '{rule.name}' was empty for every matched row.",
                            "rule_id": str(rule.id),
                            "field": key,
                        },
                    )
        issue_types.append(
            {
                "rule_id": str(rule.id),
                "name": rule.name,
                "issue_type_id": rule.issue_type_id,
                "matched_rows": matched_rows,
                "required_fields": required_report,
            },
        )
    return {
        "version_id": str(version.id),
        "mode": "snapshot" if rows else "static",
        "row_count": len(rows),
        "issue_types": issue_types,
        "high_risk": high_risk,
        "unused_mappings": unused,
    }
