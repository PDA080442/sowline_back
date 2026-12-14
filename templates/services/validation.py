"""Validate a template version against cached Jira metadata."""
from jira.models import JiraProjectMetadata, JiraSyncStatus
from templates.models import TemplateVersion

UNSUPPORTED_FIELD_TYPES = {"readonly", "timetracking"}


def _issue(severity: str, code: str, message: str, **extra) -> dict:
    payload = {"severity": severity, "code": code, "message": message}
    payload.update({key: value for key, value in extra.items() if value is not None})
    return payload


def _load_metadata(version: TemplateVersion) -> JiraProjectMetadata | None:
    connection = version.template.jira_connection
    try:
        return connection.project_metadata
    except JiraProjectMetadata.DoesNotExist:
        return None


def _source_columns(version: TemplateVersion) -> set[str] | None:
    template = version.template
    if not template.source_type or not template.source_id:
        return None
    from sources.models import GoogleSheetSource, SourceFile

    if template.source_type == "file":
        source = (
            SourceFile.objects.filter(pk=template.source_id, workspace_id=template.workspace_id)
            .prefetch_related("sheets")
            .first()
        )
        if source is None:
            return None
        names = set()
        for sheet in source.sheets.all():
            for column in sheet.columns or []:
                if isinstance(column, dict) and column.get("name"):
                    names.add(str(column["name"]))
        return names
    source = (
        GoogleSheetSource.objects.filter(pk=template.source_id, workspace_id=template.workspace_id)
        .prefetch_related("tabs")
        .first()
    )
    if source is None:
        return None
    names = set()
    for tab in source.tabs.all():
        for column in tab.columns or []:
            if isinstance(column, dict) and column.get("name"):
                names.add(str(column["name"]))
    return names


def _columns_used(mapping) -> list[str]:
    config = mapping.config or {}
    kind = mapping.source_kind
    if kind in {"column", "lookup", "default", "enum_mapping"} and config.get("column"):
        return [str(config["column"])]
    if kind in {"concat", "fallback"}:
        return [str(item) for item in config.get("columns") or []]
    return []


def validate_template_version(*, version: TemplateVersion) -> dict:
    """Return blocking errors and non-blocking warnings for a version."""
    issues: list[dict] = []
    rules = list(version.rules.prefetch_related("mappings", "parent_rule").order_by("position"))
    if not rules:
        issues.append(
            _issue("error", "RULES_REQUIRED", "Add at least one issue-type rule before publishing."),
        )
        return _report(issues)

    metadata = _load_metadata(version)
    if metadata is None or metadata.status != JiraSyncStatus.FRESH:
        issues.append(
            _issue(
                "error",
                "METADATA_NOT_READY",
                "Sync Jira project metadata before publishing this template.",
            ),
        )
        return _report(issues)

    issue_types = {item.jira_id: item for item in metadata.issue_types.all()}
    fields = {item.key: item for item in metadata.fields.all()}
    required_keys = {key for key, field in fields.items() if field.is_required}
    columns = _source_columns(version)

    for rule in rules:
        issue_type = issue_types.get(rule.issue_type_id)
        if not rule.issue_type_id or issue_type is None:
            issues.append(
                _issue(
                    "error",
                    "UNKNOWN_ISSUE_TYPE",
                    f"Rule '{rule.name}' references an issue type that is not in the Jira project.",
                    rule_id=str(rule.id),
                    field="issue_type_id",
                ),
            )
            continue
        if issue_type.is_subtask and rule.parent_rule_id is None:
            issues.append(
                _issue(
                    "error",
                    "SUBTASK_PARENT_REQUIRED",
                    f"Rule '{rule.name}' is a sub-task and needs a parent rule.",
                    rule_id=str(rule.id),
                    field="parent_rule_id",
                ),
            )
        if rule.parent_rule_id and rule.parent_rule and rule.parent_rule.issue_type_id in issue_types:
            parent_type = issue_types[rule.parent_rule.issue_type_id]
            if (
                issue_type.hierarchy_level is not None
                and parent_type.hierarchy_level is not None
                and parent_type.hierarchy_level <= issue_type.hierarchy_level
            ):
                issues.append(
                    _issue(
                        "error",
                        "INVALID_PARENT_HIERARCHY",
                        (
                            f"Rule '{rule.name}' cannot be a child of '{rule.parent_rule.name}': "
                            "parent issue type must sit above the child in the Jira hierarchy."
                        ),
                        rule_id=str(rule.id),
                        field="parent_rule_id",
                    ),
                )
        if rule.parent_rule_id and not rule.parent_column:
            issues.append(
                _issue(
                    "warning",
                    "PARENT_COLUMN_MISSING",
                    f"Rule '{rule.name}' has a parent rule but no parent_column to link rows.",
                    rule_id=str(rule.id),
                    field="parent_column",
                ),
            )

        mapped = {mapping.jira_field_key for mapping in rule.mappings.all()}
        for mapping in rule.mappings.all():
            field = fields.get(mapping.jira_field_key)
            if field is None:
                issues.append(
                    _issue(
                        "error",
                        "UNKNOWN_FIELD",
                        f"Rule '{rule.name}' maps unknown Jira field '{mapping.jira_field_key}'.",
                        rule_id=str(rule.id),
                        field=mapping.jira_field_key,
                    ),
                )
                continue
            if field.template_field_type in UNSUPPORTED_FIELD_TYPES:
                issues.append(
                    _issue(
                        "error",
                        "UNSUPPORTED_FIELD_TYPE",
                        (
                            f"Field '{mapping.jira_field_key}' on rule '{rule.name}' "
                            f"has unsupported type '{field.template_field_type}'."
                        ),
                        rule_id=str(rule.id),
                        field=mapping.jira_field_key,
                    ),
                )
            if columns is not None:
                for column in _columns_used(mapping):
                    if column not in columns:
                        issues.append(
                            _issue(
                                "warning",
                                "UNKNOWN_COLUMN",
                                f"Column '{column}' is not in the linked source.",
                                rule_id=str(rule.id),
                                field=mapping.jira_field_key,
                            ),
                        )
        missing = sorted(required_keys - mapped)
        for key in missing:
            issues.append(
                _issue(
                    "error",
                    "MISSING_REQUIRED_FIELD",
                    f"Rule '{rule.name}' does not map required Jira field '{key}'.",
                    rule_id=str(rule.id),
                    field=key,
                ),
            )

    return _report(issues)


def _report(issues: list[dict]) -> dict:
    errors = [item for item in issues if item["severity"] == "error"]
    warnings = [item for item in issues if item["severity"] == "warning"]
    return {
        "valid": not errors,
        "dry_run_allowed": not errors,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "issues": issues,
    }
