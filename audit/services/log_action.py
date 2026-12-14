from core.logging import redact_mapping


def _workspace_from_payload(payload: dict | None):
    if not payload:
        return None
    raw = payload.get("workspace_id")
    if not raw:
        return None
    from tenants.models import Workspace

    return Workspace.objects.filter(pk=raw).first()


def log_action(
    *,
    action: str,
    entity_type: str,
    entity_id: str = "",
    trace_id: str | None = None,
    actor=None,
    payload: dict | None = None,
) -> "AuditLog":
    from audit.models import AuditLog
    from core.context import get_trace_id
    from core.logging import get_logger

    logger = get_logger("audit")
    resolved_trace_id = trace_id or get_trace_id() or ""
    redacted_payload = redact_mapping(payload or {})
    workspace = _workspace_from_payload(payload)

    audit_log = AuditLog.objects.create(
        trace_id=resolved_trace_id,
        actor=actor,
        workspace=workspace,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        payload_snapshot=redacted_payload,
    )

    logger.info(
        "audit_action",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        audit_log_id=str(audit_log.id),
    )
    return audit_log
