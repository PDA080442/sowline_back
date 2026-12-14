"""Publish time windows and the per-connection request budget."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework import status

from core.exceptions import ApiError
from imports.models import PublishWindow


def window_for(*, workspace, connection) -> PublishWindow | None:
    if connection is not None:
        specific = (
            PublishWindow.objects.filter(workspace=workspace, connection=connection, enabled=True)
            .order_by("-created_at")
            .first()
        )
        if specific is not None:
            return specific
    return (
        PublishWindow.objects.filter(workspace=workspace, connection__isnull=True, enabled=True)
        .order_by("-created_at")
        .first()
    )


def rate_budget(connection) -> tuple[int, float]:
    window = None
    if connection is not None:
        window = window_for(workspace=connection.workspace, connection=connection)
    if window is None:
        return 20, 1.0
    return window.requests_per_window, float(window.window_seconds)


def _local_now(window: PublishWindow, now: datetime | None) -> datetime:
    current = now or timezone.now()
    if timezone.is_naive(current):
        current = timezone.make_aware(current, timezone.utc)
    try:
        zone = ZoneInfo(window.timezone or "UTC")
    except Exception:
        zone = ZoneInfo("UTC")
    return current.astimezone(zone)


def _inside(window: PublishWindow, local: datetime) -> bool:
    days = window.days_of_week or list(range(7))
    if local.weekday() not in days:
        return False
    minute = local.hour * 60 + local.minute
    start = window.start_minute
    end = window.end_minute
    if start == end:
        return True
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end


def next_open(window: PublishWindow, now: datetime | None = None) -> datetime:
    local = _local_now(window, now)
    for offset in range(8):
        day = local + timedelta(days=offset)
        candidate = day.replace(hour=window.start_minute // 60, minute=window.start_minute % 60, second=0, microsecond=0)
        if offset == 0 and _inside(window, local):
            return local
        if candidate.weekday() in (window.days_of_week or list(range(7))) and candidate >= local:
            return candidate
    return local + timedelta(days=1)


def assert_publish_allowed(*, workspace, connection, now: datetime | None = None) -> None:
    window = window_for(workspace=workspace, connection=connection)
    if window is None:
        return
    local = _local_now(window, now)
    if _inside(window, local):
        return
    opens = next_open(window, now)
    raise ApiError(
        detail="Publish is outside the allowed time window.",
        code="PUBLISH_WINDOW_CLOSED",
        field_errors={"window": [opens.isoformat()]},
        status_code=status.HTTP_400_BAD_REQUEST,
    )
