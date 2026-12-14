"""Workspace-scoped audit feed."""
from django.db.models import Q
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import AuditLog
from imports.services.access import require_member


class AuditLogListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        workspace = require_member(workspace_id=workspace_id, user=request.user)
        qs = AuditLog.objects.filter(
            Q(workspace=workspace) | Q(payload_snapshot__workspace_id=str(workspace.id)),
        ).select_related("actor")
        action = request.query_params.get("action") or ""
        entity_type = request.query_params.get("entity_type") or ""
        if action:
            qs = qs.filter(action=action)
        if entity_type:
            qs = qs.filter(entity_type=entity_type)
        rows = []
        for entry in qs.order_by("-created_at")[:200]:
            rows.append(
                {
                    "id": str(entry.id),
                    "action": entry.action,
                    "entity_type": entry.entity_type,
                    "entity_id": entry.entity_id,
                    "actor_id": str(entry.actor_id) if entry.actor_id else None,
                    "trace_id": entry.trace_id,
                    "payload": entry.payload_snapshot or {},
                    "created_at": entry.created_at,
                },
            )
        return Response(rows)
