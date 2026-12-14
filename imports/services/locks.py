"""Optimistic edit leases for templates and import jobs."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts.models import User
from core.exceptions import ApiError
from imports.models import EditLock
from imports.services.access import require_editor, require_member

DEFAULT_TTL_SECONDS = 300


def _active(lock: EditLock | None) -> EditLock | None:
    if lock is None:
        return None
    if lock.expires_at <= timezone.now():
        lock.delete()
        return None
    return lock


def hold_lock(*, workspace, target_type: str, target_id, user: User, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> EditLock:
    expires = timezone.now() + timedelta(seconds=max(ttl_seconds, 30))
    with transaction.atomic():
        current = _active(EditLock.objects.select_for_update().filter(target_type=target_type, target_id=target_id).first())
        if current and current.locked_by_id != user.id:
            raise ApiError(
                detail="Someone else is editing this object.",
                code="LOCKED",
                field_errors={"locked_by_id": [str(current.locked_by_id)]},
                status_code=status.HTTP_409_CONFLICT,
            )
        if current:
            current.expires_at = expires
            current.save(update_fields=["expires_at", "updated_at"])
            return current
        return EditLock.objects.create(
            workspace=workspace,
            target_type=target_type,
            target_id=target_id,
            locked_by=user,
            expires_at=expires,
        )


def release_lock(*, workspace, target_type: str, target_id, user: User) -> None:
    lock = EditLock.objects.filter(
        workspace=workspace,
        target_type=target_type,
        target_id=target_id,
        locked_by=user,
    ).first()
    if lock:
        lock.delete()


def acquire_for_api(*, workspace_id, user: User, target_type: str, target_id, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> EditLock:
    workspace = require_member(workspace_id=workspace_id, user=user)
    require_editor(user=user, workspace=workspace, action="acquire_lock")
    return hold_lock(
        workspace=workspace,
        target_type=target_type,
        target_id=target_id,
        user=user,
        ttl_seconds=ttl_seconds,
    )
