from django.urls import path

from audit.views import AuditLogListView

urlpatterns = [
    path(
        "workspaces/<uuid:workspace_id>/audit-logs/",
        AuditLogListView.as_view(),
        name="audit-log-list",
    ),
]
