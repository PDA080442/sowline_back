"""Explain how one source row becomes Jira fields."""
from accounts.models import User
from templates.models import TemplateVersion
from templates.services.access import require_member
from templates.services.transforms import apply_steps, compile_mapping, load_tables


def _matches(rule, row: dict) -> bool:
    row_filter = rule.row_filter or {}
    if row_filter.get("match") == "all" or not row_filter:
        return True
    column = row_filter.get("column")
    expected = row_filter.get("equals")
    actual = row.get(column)
    return str(actual if actual is not None else "") == str(expected if expected is not None else "")


def _tables_for(version: TemplateVersion) -> dict:
    ids = []
    for rule in version.rules.all():
        for mapping in rule.mappings.all():
            for step in compile_mapping(mapping):
                if step.get("op") == "lookup" and step.get("lookup_table_id"):
                    ids.append(step["lookup_table_id"])
    return load_tables(ids)


def preview_row(*, version: TemplateVersion, user: User, row: dict, rule_id=None) -> dict:
    require_member(workspace_id=version.template.workspace_id, user=user)
    if not isinstance(row, dict):
        row = {}
    rules = list(version.rules.prefetch_related("mappings").order_by("position"))
    if rule_id is not None:
        rules = [rule for rule in rules if str(rule.id) == str(rule_id)]
    tables = _tables_for(version)
    matched = []
    for rule in rules:
        if rule_id is None and not _matches(rule, row):
            continue
        fields = []
        errors = []
        for mapping in rule.mappings.all():
            steps = compile_mapping(mapping)
            try:
                value, trace = apply_steps(steps, row, tables)
            except Exception as exc:  # noqa: BLE001 - surface transform failures in the explain payload
                value = ""
                trace = []
                errors.append(
                    {
                        "code": "TRANSFORM_FAILED",
                        "field": mapping.jira_field_key,
                        "message": str(exc),
                    },
                )
            fields.append(
                {
                    "jira_field_key": mapping.jira_field_key,
                    "jira_field_name": mapping.jira_field_name,
                    "value": value,
                    "steps": trace,
                },
            )
            if value.strip() == "" and mapping.jira_field_key == "summary":
                errors.append(
                    {
                        "code": "EMPTY_VALUE",
                        "field": mapping.jira_field_key,
                        "message": "Summary resolved to an empty value.",
                    },
                )
        parent_key = ""
        if rule.parent_column:
            parent_key = str(row.get(rule.parent_column) or "")
        matched.append(
            {
                "rule_id": str(rule.id),
                "rule_name": rule.name,
                "issue_type_id": rule.issue_type_id,
                "issue_type_name": rule.issue_type_name,
                "parent_key": parent_key,
                "fields": fields,
                "errors": errors,
            },
        )
    return {
        "version_id": str(version.id),
        "matched": bool(matched),
        "rules": matched,
    }
