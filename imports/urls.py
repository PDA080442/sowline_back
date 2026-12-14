"""URL routes for import jobs."""
from django.urls import path

from imports.views import (
    ImportJobCancelView,
    ImportJobDetailView,
    ImportScheduleListCreateView,
    ImportJobDiffView,
    ImportJobErrorsView,
    ImportJobListCreateView,
    ImportJobPlanView,
    ImportJobPublishView,
    ImportJobRerunView,
    ImportJobRowsView,
)

urlpatterns = [
    path(
        "workspaces/<uuid:workspace_id>/import-schedules/",
        ImportScheduleListCreateView.as_view(),
        name="import-schedule-list-create",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/",
        ImportJobListCreateView.as_view(),
        name="import-job-list-create",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/<uuid:pk>/",
        ImportJobDetailView.as_view(),
        name="import-job-detail",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/<uuid:pk>/cancel/",
        ImportJobCancelView.as_view(),
        name="import-job-cancel",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/<uuid:pk>/rows/",
        ImportJobRowsView.as_view(),
        name="import-job-rows",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/<uuid:pk>/plan/",
        ImportJobPlanView.as_view(),
        name="import-job-plan",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/<uuid:pk>/diff/",
        ImportJobDiffView.as_view(),
        name="import-job-diff",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/<uuid:pk>/rerun/",
        ImportJobRerunView.as_view(),
        name="import-job-rerun",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/<uuid:pk>/publish/",
        ImportJobPublishView.as_view(),
        name="import-job-publish",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-jobs/<uuid:pk>/errors/",
        ImportJobErrorsView.as_view(),
        name="import-job-errors",
    ),
]
