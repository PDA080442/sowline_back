from django.urls import path

from core.views import HealthLiveView, HealthReadyView, WorkspaceQueueView

urlpatterns = [
    path("health/", HealthLiveView.as_view(), name="health-live"),
    path("health/live/", HealthLiveView.as_view(), name="health-live-explicit"),
    path("ready/", HealthReadyView.as_view(), name="health-ready"),
    path("health/ready/", HealthReadyView.as_view(), name="health-ready-explicit"),
    path(
        "api/workspaces/<uuid:workspace_id>/ops/queues/",
        WorkspaceQueueView.as_view(),
        name="workspace-queues",
    ),
]
