"""Per-user notification switches stored on Profile.notification_preferences."""
from accounts.models import Profile
from core.exceptions import ApiError

KINDS = (
    "import_job.finished",
    "import_job.dry_run.finished",
    "jira_connection.failed",
    "workspace.invite",
    "critical.failure",
)


def resolved(stored: dict | None) -> dict:
    stored = stored or {}
    kinds_in = stored.get("kinds") or {}
    kinds = {}
    for kind in KINDS:
        entry = kinds_in.get(kind) or {}
        kinds[kind] = {
            "email": bool(entry.get("email", True)),
            "in_app": bool(entry.get("in_app", True)),
        }
    return {
        "email_enabled": bool(stored.get("email_enabled", True)),
        "in_app_enabled": bool(stored.get("in_app_enabled", True)),
        "kinds": kinds,
    }


def channel_allowed(user, kind: str, channel: str) -> bool:
    profile = Profile.objects.filter(user=user).first()
    prefs = resolved(profile.notification_preferences if profile else {})
    if channel == "email" and not prefs["email_enabled"]:
        return False
    if channel == "in_app" and not prefs["in_app_enabled"]:
        return False
    entry = prefs["kinds"].get(kind)
    if entry is None:
        return True
    return bool(entry.get(channel, True))


def _require_bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        raise ApiError(
            detail="Invalid notification preferences.",
            code="VALIDATION_ERROR",
            status_code=400,
            field_errors={field: ["Must be true or false."]},
        )
    return value


def save_preferences(user, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ApiError(
            detail="Invalid notification preferences.",
            code="VALIDATION_ERROR",
            status_code=400,
        )
    profile, _created = Profile.objects.get_or_create(user=user)
    current = dict(profile.notification_preferences or {})
    if "email_enabled" in data:
        current["email_enabled"] = _require_bool(data["email_enabled"], "email_enabled")
    if "in_app_enabled" in data:
        current["in_app_enabled"] = _require_bool(data["in_app_enabled"], "in_app_enabled")
    if "kinds" in data:
        incoming = data["kinds"]
        if not isinstance(incoming, dict):
            raise ApiError(
                detail="Invalid notification preferences.",
                code="VALIDATION_ERROR",
                status_code=400,
                field_errors={"kinds": ["Expected an object of notice kinds."]},
            )
        stored_kinds = dict(current.get("kinds") or {})
        for kind, entry in incoming.items():
            if kind not in KINDS:
                raise ApiError(
                    detail="Unknown notification kind.",
                    code="VALIDATION_ERROR",
                    status_code=400,
                    field_errors={"kinds": [f"Unknown kind {kind}."]},
                )
            if not isinstance(entry, dict):
                raise ApiError(
                    detail="Invalid notification preferences.",
                    code="VALIDATION_ERROR",
                    status_code=400,
                    field_errors={kind: ["Expected email and in_app flags."]},
                )
            slot = dict(stored_kinds.get(kind) or {})
            for channel in ("email", "in_app"):
                if channel in entry:
                    slot[channel] = _require_bool(entry[channel], f"{kind}.{channel}")
            stored_kinds[kind] = slot
        current["kinds"] = stored_kinds
    profile.notification_preferences = current
    profile.save(update_fields=["notification_preferences", "updated_at"])
    return resolved(current)


def read_preferences(user) -> dict:
    profile = Profile.objects.filter(user=user).first()
    return resolved(profile.notification_preferences if profile else {})
