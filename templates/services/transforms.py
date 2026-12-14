"""Declarative value transforms shared by template mappings."""
import re

from rest_framework import status

from core.exceptions import ApiError
from templates.models import LookupTable, TemplateFieldMapping

TRANSFORM_CATALOG = [
    {"op": "column", "params": ["column"], "description": "Read a source column."},
    {"op": "constant", "params": ["value"], "description": "Use a fixed value."},
    {"op": "trim", "params": [], "description": "Strip surrounding whitespace."},
    {"op": "lowercase", "params": [], "description": "Lowercase the current value."},
    {"op": "normalize", "params": [], "description": "Trim and collapse internal whitespace."},
    {"op": "concat", "params": ["columns", "separator"], "description": "Join several columns."},
    {"op": "split", "params": ["separator", "index"], "description": "Take one part of the current value."},
    {"op": "default", "params": ["value"], "description": "Use value when the current value is empty."},
    {"op": "fallback", "params": ["columns"], "description": "First non-empty column, else the current value."},
    {"op": "enum_mapping", "params": ["mapping"], "description": "Map the current value through an inline dictionary."},
    {"op": "lookup", "params": ["lookup_table_id"], "description": "Map the current value through a workspace lookup table."},
]

_REQUIRED = {
    "column": ("column",),
    "constant": ("value",),
    "concat": ("columns",),
    "split": ("separator", "index"),
    "default": ("value",),
    "fallback": ("columns",),
    "enum_mapping": ("mapping",),
    "lookup": ("lookup_table_id",),
}


def catalog() -> list[dict]:
    return TRANSFORM_CATALOG


def _fail(path: str, message: str) -> None:
    raise ApiError(
        detail=message,
        code="VALIDATION_ERROR",
        field_errors={path: [message]},
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def validate_pipeline(pipeline, *, workspace=None, path: str = "pipeline") -> None:
    if not isinstance(pipeline, list) or not pipeline:
        _fail(path, "pipeline must be a non-empty list of transform steps.")
    known = {item["op"] for item in TRANSFORM_CATALOG}
    table_ids = []
    for index, step in enumerate(pipeline):
        step_path = f"{path}[{index}]"
        if not isinstance(step, dict) or not step.get("op"):
            _fail(step_path, "Each step needs an op.")
        op = step["op"]
        if op not in known:
            _fail(step_path, f"Unknown transform '{op}'.")
        for key in _REQUIRED.get(op, ()):
            if step.get(key) in (None, "", []):
                _fail(step_path, f"Step '{op}' requires '{key}'.")
        if op in {"concat", "fallback"}:
            columns = step.get("columns")
            if not isinstance(columns, list) or not all(isinstance(item, str) and item.strip() for item in columns):
                _fail(step_path, "columns must be a list of column names.")
        if op == "enum_mapping" and not isinstance(step.get("mapping"), dict):
            _fail(step_path, "mapping must be an object.")
        if op == "split" and not isinstance(step.get("index"), int):
            _fail(step_path, "index must be an integer.")
        if op == "lookup":
            table_ids.append(step["lookup_table_id"])
    if table_ids and workspace is not None:
        found = set(
            LookupTable.objects.filter(
                workspace=workspace,
                is_active=True,
                pk__in=table_ids,
            ).values_list("pk", flat=True),
        )
        for table_id in table_ids:
            if _as_uuid(table_id) not in found:
                _fail(path, f"Lookup table '{table_id}' was not found in this workspace.")


def _as_uuid(value):
    import uuid

    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def compile_mapping(mapping: TemplateFieldMapping) -> list[dict]:
    config = mapping.config or {}
    if mapping.source_kind == "pipeline" or config.get("pipeline"):
        return list(config.get("pipeline") or [])
    kind = mapping.source_kind
    if kind == "column":
        return [{"op": "column", "column": config.get("column", "")}]
    if kind == "constant":
        return [{"op": "constant", "value": config.get("value", "")}]
    if kind == "concat":
        return [{"op": "concat", "columns": config.get("columns") or [], "separator": config.get("separator", " ")}]
    if kind == "fallback":
        return [{"op": "fallback", "columns": config.get("columns") or []}]
    if kind == "default":
        return [
            {"op": "column", "column": config.get("column", "")},
            {"op": "default", "value": config.get("value", "")},
        ]
    if kind == "enum_mapping":
        return [
            {"op": "column", "column": config.get("column", "")},
            {"op": "enum_mapping", "mapping": config.get("mapping") or {}, "default": config.get("default")},
        ]
    if kind == "lookup":
        steps = [{"op": "column", "column": config.get("column", "")}]
        if config.get("lookup_table_id"):
            steps.append({"op": "lookup", "lookup_table_id": config["lookup_table_id"], "default": config.get("default")})
        else:
            steps.append({"op": "enum_mapping", "mapping": config.get("table") or {}, "default": config.get("default")})
        return steps
    return []


def _text(value) -> str:
    if value is None:
        return ""
    return str(value)


def apply_steps(steps: list[dict], row: dict, tables: dict | None = None) -> tuple[str, list[dict]]:
    """Run a pipeline. tables maps lookup table id (str) to {source: target}."""
    tables = tables or {}
    current = ""
    trace = []
    for step in steps:
        op = step.get("op")
        before = current
        if op == "column":
            current = _text(row.get(step.get("column")))
        elif op == "constant":
            current = _text(step.get("value"))
        elif op == "trim":
            current = current.strip()
        elif op == "lowercase":
            current = current.lower()
        elif op == "normalize":
            current = re.sub(r"\s+", " ", current).strip()
        elif op == "concat":
            separator = _text(step.get("separator") if step.get("separator") is not None else " ")
            current = separator.join(_text(row.get(column)) for column in step.get("columns") or [])
        elif op == "split":
            parts = current.split(_text(step.get("separator")))
            index = step.get("index") or 0
            current = parts[index] if 0 <= index < len(parts) else ""
        elif op == "default":
            if current.strip() == "":
                current = _text(step.get("value"))
        elif op == "fallback":
            chosen = ""
            for column in step.get("columns") or []:
                candidate = _text(row.get(column)).strip()
                if candidate:
                    chosen = _text(row.get(column))
                    break
            if chosen:
                current = chosen
        elif op == "enum_mapping":
            mapping = {str(key): _text(value) for key, value in (step.get("mapping") or {}).items()}
            if current in mapping:
                current = mapping[current]
            elif step.get("default") is not None:
                current = _text(step.get("default"))
        elif op == "lookup":
            table = tables.get(str(step.get("lookup_table_id"))) or {}
            if current in table:
                current = _text(table[current])
            elif step.get("default") is not None:
                current = _text(step.get("default"))
        trace.append({"op": op, "before": before, "after": current})
    return current, trace


def load_tables(table_ids) -> dict[str, dict]:
    if not table_ids:
        return {}
    tables = LookupTable.objects.filter(pk__in=list(table_ids), is_active=True).prefetch_related("entries")
    payload = {}
    for table in tables:
        payload[str(table.id)] = {entry.source_value: entry.target_value for entry in table.entries.all()}
    return payload
