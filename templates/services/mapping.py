"""Replace draft rules and field mappings for a template version."""
from django.db import transaction
from rest_framework import status

from accounts.models import User
from core.exceptions import ApiError
from core.logging import get_logger
from templates.models import (
    MappingSourceKind,
    TemplateFieldMapping,
    TemplateRule,
    TemplateVersion,
    TemplateVersionStatus,
)
from templates.services.access import require_editor
from templates.services.templates import _audit, get_version

logger = get_logger("templates.mapping")

_CONFIG_REQUIREMENTS = {
    MappingSourceKind.COLUMN: ("column",),
    MappingSourceKind.CONSTANT: ("value",),
    MappingSourceKind.CONCAT: ("columns",),
    MappingSourceKind.LOOKUP: ("column", "table"),
    MappingSourceKind.FALLBACK: ("columns",),
    MappingSourceKind.DEFAULT: ("column", "value"),
    MappingSourceKind.ENUM_MAPPING: ("column", "mapping"),
}


def _require_draft(version: TemplateVersion, user: User) -> None:
    require_editor(user=user, workspace=version.template.workspace, action="replace_rules")
    if not version.template.is_active:
        raise ApiError(
            detail="Deactivated templates cannot be edited.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if version.status != TemplateVersionStatus.DRAFT:
        raise ApiError(
            detail="Only draft versions can be edited.",
            code="VERSION_NOT_EDITABLE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


def _check_config(source_kind: str, config: dict, path: str, workspace=None) -> None:
    if not isinstance(config, dict):
        raise ApiError(
            detail="Mapping config must be an object.",
            code="VALIDATION_ERROR",
            field_errors={path: ["Mapping config must be an object."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if source_kind == MappingSourceKind.PIPELINE or config.get("pipeline"):
        from templates.services.transforms import validate_pipeline

        validate_pipeline(config.get("pipeline"), workspace=workspace, path=path)
        return
    required = _CONFIG_REQUIREMENTS.get(source_kind, ())
    for key in required:
        if key not in config or config[key] in (None, "", []):
            raise ApiError(
                detail=f"Mapping config is missing '{key}'.",
                code="VALIDATION_ERROR",
                field_errors={path: [f"'{key}' is required for source_kind '{source_kind}'."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    if source_kind in {MappingSourceKind.CONCAT, MappingSourceKind.FALLBACK}:
        columns = config.get("columns")
        if not isinstance(columns, list) or not all(isinstance(item, str) and item.strip() for item in columns):
            raise ApiError(
                detail="columns must be a list of column names.",
                code="VALIDATION_ERROR",
                field_errors={path: ["columns must be a non-empty list of column names."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    if source_kind == MappingSourceKind.LOOKUP and not isinstance(config.get("table"), dict):
        raise ApiError(
            detail="lookup table must be an object.",
            code="VALIDATION_ERROR",
            field_errors={path: ["table must be an object of source value to Jira value."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if source_kind == MappingSourceKind.ENUM_MAPPING and not isinstance(config.get("mapping"), dict):
        raise ApiError(
            detail="enum mapping must be an object.",
            code="VALIDATION_ERROR",
            field_errors={path: ["mapping must be an object of source value to Jira value."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )


def _check_row_filter(row_filter, path: str) -> dict:
    if row_filter in (None, {}):
        return {"match": "all"}
    if not isinstance(row_filter, dict):
        raise ApiError(
            detail="row_filter must be an object.",
            code="VALIDATION_ERROR",
            field_errors={path: ["row_filter must be an object."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if row_filter.get("match") == "all":
        return {"match": "all"}
    column = row_filter.get("column")
    if not isinstance(column, str) or not column.strip() or "equals" not in row_filter:
        raise ApiError(
            detail="row_filter needs column and equals, or match=all.",
            code="VALIDATION_ERROR",
            field_errors={path: ["Use {match: all} or {column, equals}."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return {"column": column.strip(), "equals": row_filter.get("equals")}


@transaction.atomic
def replace_rules(*, version: TemplateVersion, user: User, rules: list[dict]) -> TemplateVersion:
    _require_draft(version, user)
    if not rules:
        raise ApiError(
            detail="At least one rule is required.",
            code="VALIDATION_ERROR",
            field_errors={"rules": ["At least one rule is required."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    client_keys = [rule["client_key"] for rule in rules]
    if len(client_keys) != len(set(client_keys)):
        raise ApiError(
            detail="client_key values must be unique.",
            code="VALIDATION_ERROR",
            field_errors={"rules": ["client_key values must be unique within the version."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    known = set(client_keys)
    positions = []
    for index, rule in enumerate(rules):
        parent_key = rule.get("parent_client_key") or None
        if parent_key and parent_key not in known:
            raise ApiError(
                detail="parent_client_key does not match a rule.",
                code="VALIDATION_ERROR",
                field_errors={f"rules[{index}].parent_client_key": ["Unknown parent_client_key."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if parent_key == rule["client_key"]:
            raise ApiError(
                detail="A rule cannot be its own parent.",
                code="VALIDATION_ERROR",
                field_errors={f"rules[{index}].parent_client_key": ["A rule cannot be its own parent."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        position = rule.get("position", index)
        positions.append(position)
        seen_fields = set()
        for mapping_index, mapping in enumerate(rule.get("mappings") or []):
            field_key = mapping["jira_field_key"].strip()
            if field_key in seen_fields:
                raise ApiError(
                    detail="Duplicate Jira field on a rule.",
                    code="VALIDATION_ERROR",
                    field_errors={
                        f"rules[{index}].mappings[{mapping_index}].jira_field_key": [
                            f"Field '{field_key}' is mapped more than once.",
                        ],
                    },
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            seen_fields.add(field_key)
            _check_config(
                mapping["source_kind"],
                mapping.get("config") or {},
                f"rules[{index}].mappings[{mapping_index}].config",
                workspace=version.template.workspace,
            )
        _check_row_filter(rule.get("row_filter"), f"rules[{index}].row_filter")

    if len(positions) != len(set(positions)):
        raise ApiError(
            detail="Rule positions must be unique.",
            code="VALIDATION_ERROR",
            field_errors={"rules": ["Rule positions must be unique."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    parent_of = {rule["client_key"]: (rule.get("parent_client_key") or None) for rule in rules}
    for key in parent_of:
        seen = set()
        cursor = key
        while cursor:
            if cursor in seen:
                raise ApiError(
                    detail="Parent links contain a cycle.",
                    code="VALIDATION_ERROR",
                    field_errors={"rules": ["Parent links contain a cycle."]},
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            seen.add(cursor)
            cursor = parent_of.get(cursor)

    TemplateRule.objects.filter(version=version).delete()
    created: dict[str, TemplateRule] = {}
    for index, rule in enumerate(rules):
        row_filter = _check_row_filter(rule.get("row_filter"), f"rules[{index}].row_filter")
        created[rule["client_key"]] = TemplateRule.objects.create(
            version=version,
            name=rule["name"].strip(),
            position=rule.get("position", index),
            issue_type_id=(rule.get("issue_type_id") or "").strip(),
            issue_type_name=(rule.get("issue_type_name") or "").strip(),
            key_column=(rule.get("key_column") or "").strip(),
            parent_column=(rule.get("parent_column") or "").strip(),
            row_filter=row_filter,
        )
    for rule in rules:
        parent_key = rule.get("parent_client_key") or None
        if parent_key:
            saved = created[rule["client_key"]]
            saved.parent_rule = created[parent_key]
            saved.save(update_fields=["parent_rule"])
        mappings = []
        for mapping_index, mapping in enumerate(rule.get("mappings") or []):
            mappings.append(
                TemplateFieldMapping(
                    rule=created[rule["client_key"]],
                    position=mapping.get("position", mapping_index),
                    jira_field_key=mapping["jira_field_key"].strip(),
                    jira_field_name=(mapping.get("jira_field_name") or "").strip(),
                    source_kind=mapping["source_kind"],
                    config=mapping.get("config") or {},
                ),
            )
        if mappings:
            TemplateFieldMapping.objects.bulk_create(mappings)

    template = version.template
    _audit(
        "import_template.rules.replace",
        template,
        user,
        {"version_number": version.version_number, "rule_count": len(rules)},
    )
    logger.info(
        "template_rules_replaced",
        template_id=str(template.id),
        version_id=str(version.id),
        rule_count=len(rules),
    )
    return get_version(template=template, version_id=version.id, user=user)
