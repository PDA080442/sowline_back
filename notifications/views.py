from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from notifications.services import mark_read, unread_for


def _payload(note):
    return {
        "id": str(note.id),
        "workspace_id": str(note.workspace_id) if note.workspace_id else None,
        "kind": note.kind,
        "title": note.title,
        "body": note.body,
        "payload": note.payload or {},
        "read_at": note.read_at,
        "created_at": note.created_at,
    }


class NotificationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response([_payload(note) for note in unread_for(user=request.user)])


class NotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        note = mark_read(user=request.user, notification_id=pk)
        if note is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(_payload(note))
