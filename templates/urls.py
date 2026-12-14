"""URL routes for import templates nested under workspaces."""
from django.urls import path

from templates.views import (
    ConnectionFieldHintsView,
    ImportTemplateCopyView,
    ImportTemplateDeactivateView,
    ImportTemplateDetailView,
    ImportTemplateListCreateView,
    TemplateVersionDetailView,
    TemplateVersionListCreateView,
    TemplateVersionPublishView,
    TemplateVersionRulesView,
    TemplateVersionValidateView,
)

urlpatterns = [
    path(
        "workspaces/<uuid:workspace_id>/jira-connections/<uuid:connection_id>/field-hints/",
        ConnectionFieldHintsView.as_view(),
        name="jira-connection-field-hints",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/",
        ImportTemplateListCreateView.as_view(),
        name="import-template-list-create",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/<uuid:pk>/",
        ImportTemplateDetailView.as_view(),
        name="import-template-detail",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/<uuid:pk>/deactivate/",
        ImportTemplateDeactivateView.as_view(),
        name="import-template-deactivate",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/<uuid:pk>/copy/",
        ImportTemplateCopyView.as_view(),
        name="import-template-copy",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/<uuid:pk>/versions/",
        TemplateVersionListCreateView.as_view(),
        name="import-template-version-list-create",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/<uuid:pk>/versions/<uuid:version_id>/",
        TemplateVersionDetailView.as_view(),
        name="import-template-version-detail",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/<uuid:pk>/versions/<uuid:version_id>/publish/",
        TemplateVersionPublishView.as_view(),
        name="import-template-version-publish",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/<uuid:pk>/versions/<uuid:version_id>/rules/",
        TemplateVersionRulesView.as_view(),
        name="import-template-version-rules",
    ),
    path(
        "workspaces/<uuid:workspace_id>/import-templates/<uuid:pk>/versions/<uuid:version_id>/validate/",
        TemplateVersionValidateView.as_view(),
        name="import-template-version-validate",
    ),
]
