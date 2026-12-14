"""CRUD for workspace lookup tables."""
from django.db import transaction
from rest_framework import status

from accounts.models import User
from audit.services.log_action import log_action
from core.exceptions import ApiError
from templates.models import LookupEntry, LookupTable
from templates.services.access import require_editor, require_member


def _unique_entries(entries: list[dict]) -> list[dict]:
    seen = set()
    cleaned = []
    for entry in entries:
        source = str(entry.get("source_value", "")).strip()
        if not source:
            raise ApiError(
                detail="Lookup entries need a source value.",
                code="VALIDATION_ERROR",
                field_errors={"entries": ["Each entry needs a source_value."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if source in seen:
            raise ApiError(
                detail="Duplicate lookup source value.",
                code="VALIDATION_ERROR",
                field_errors={"entries": [f"Duplicate source value '{source}'."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        seen.add(source)
        cleaned.append({"source_value": source, "target_value": str(entry.get("target_value", ""))})
    return cleaned


def list_lookup_tables(*, workspace_id, user: User):
    workspace = require_member(workspace_id=workspace_id, user=user)
    return list(
        LookupTable.objects.filter(workspace=workspace, is_active=True)
        .prefetch_related("entries")
        .order_by("name"),
    )


def get_lookup_table(*, workspace_id, table_id, user: User) -> LookupTable:
    workspace = require_member(workspace_id=workspace_id, user=user)
    try:
        return LookupTable.objects.prefetch_related("entries").get(
            pk=table_id,
            workspace=workspace,
            is_active=True,
        )
    except LookupTable.DoesNotExist as exc:
        raise ApiError(
            detail="Lookup table not found.",
            code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc


@transaction.atomic
def create_lookup_table(*, workspace_id, user: User, name: str, description: str, entries: list[dict]) -> LookupTable:
    workspace = require_member(workspace_id=workspace_id, user=user)
    require_editor(user=user, workspace=workspace, action="create_lookup_table")
    cleaned = name.strip()
    if LookupTable.objects.filter(workspace=workspace, name=cleaned, is_active=True).exists():
        raise ApiError(
            detail="An active lookup table with this name already exists.",
            code="VALIDATION_ERROR",
            field_errors={"name": ["An active lookup table with this name already exists."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    table = LookupTable.objects.create(
        workspace=workspace,
        name=cleaned,
        description=description or "",
        created_by=user,
    )
    LookupEntry.objects.bulk_create(
        [
            LookupEntry(table=table, source_value=item["source_value"], target_value=item["target_value"])
            for item in _unique_entries(entries)
        ],
    )
    log_action(
        action="lookup_table.create",
        entity_type="lookup_table",
        entity_id=str(table.id),
        actor=user,
        payload={"name": cleaned, "workspace_id": str(workspace.id)},
    )
    return get_lookup_table(workspace_id=workspace.id, table_id=table.id, user=user)


@transaction.atomic
def update_lookup_table(*, table: LookupTable, user: User, name: str | None, description: str | None, entries) -> LookupTable:
    require_editor(user=user, workspace=table.workspace, action="update_lookup_table")
    if name is not None and name.strip() != table.name:
        cleaned = name.strip()
        if LookupTable.objects.filter(workspace=table.workspace, name=cleaned, is_active=True).exclude(pk=table.pk).exists():
            raise ApiError(
                detail="An active lookup table with this name already exists.",
                code="VALIDATION_ERROR",
                field_errors={"name": ["An active lookup table with this name already exists."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        table.name = cleaned
    if description is not None:
        table.description = description
    table.save()
    if entries is not None:
        cleaned_entries = _unique_entries(entries)
        table.entries.all().delete()
        LookupEntry.objects.bulk_create(
            [
                LookupEntry(table=table, source_value=item["source_value"], target_value=item["target_value"])
                for item in cleaned_entries
            ],
        )
    log_action(
        action="lookup_table.update",
        entity_type="lookup_table",
        entity_id=str(table.id),
        actor=user,
        payload={"name": table.name},
    )
    return get_lookup_table(workspace_id=table.workspace_id, table_id=table.id, user=user)


@transaction.atomic
def deactivate_lookup_table(*, table: LookupTable, user: User) -> LookupTable:
    require_editor(user=user, workspace=table.workspace, action="deactivate_lookup_table")
    table.is_active = False
    table.save(update_fields=["is_active", "updated_at"])
    log_action(
        action="lookup_table.deactivate",
        entity_type="lookup_table",
        entity_id=str(table.id),
        actor=user,
        payload={"name": table.name},
    )
    table.refresh_from_db()
    return table
