"""Thin DRF views for import templates and versions."""
from drf_spectacular.utils import extend_schema_view
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from templates.openapi import (
    lookup_table_deactivate_schema,
    lookup_table_detail_schema,
    lookup_table_list_create_schema,
    template_copy_schema,
    template_fork_schema,
    template_library_schema,
    template_share_schema,
    template_unshare_schema,
    transform_catalog_schema,
    template_deactivate_schema,
    template_detail_schema,
    template_list_create_schema,
    template_update_schema,
    version_create_schema,
    version_detail_schema,
    version_list_schema,
    version_archive_schema,
    version_comments_schema,
    version_compare_schema,
    version_coverage_schema,
    version_preview_schema,
    template_migration_schema,
    version_publish_schema,
    version_review_schema,
    version_submit_review_schema,
    field_hints_schema,
    version_rules_schema,
    version_update_schema,
    version_validate_schema,
)
from templates.serializers import (
    ConnectionFieldHintsSerializer,
    LookupTableSerializer,
    LookupTableUpdateSerializer,
    LookupTableWriteSerializer,
    ImportTemplateCopySerializer,
    FieldCoverageSerializer,
    PreviewRowRequestSerializer,
    PreviewRowResponseSerializer,
    ReviewCommentSerializer,
    ReviewCommentWriteSerializer,
    ReviewDecisionSerializer,
    RulesReplaceSerializer,
    VersionCompareSerializer,
    TemplateValidationSerializer,
    ImportTemplateCreateSerializer,
    ImportTemplateSerializer,
    ImportTemplateUpdateSerializer,
    MigrationReportSerializer,
    PublishConfirmSerializer,
    TemplateShareSerializer,
    TemplateVersionCreateSerializer,
    TemplateVersionSerializer,
    TemplateVersionSummarySerializer,
    TemplateVersionUpdateSerializer,
)
from templates.services import lookups as lookup_service
from templates.services import review as review_service
from templates.services.coverage import field_coverage
from templates.services.preview import preview_row
from templates.services import mapping as mapping_service
from templates.services import marketplace as marketplace_service
from templates.services.migration import migration_report
from templates.services.hints import issue_type_field_hints
from templates.services.transforms import catalog as transform_catalog
from templates.services import templates as template_service
from templates.services.validation import validate_template_version


def _include_inactive(request) -> bool:
    raw = str(request.query_params.get("include_inactive", "")).lower()
    return raw in {"1", "true", "yes"}


@extend_schema_view(
    get=template_list_create_schema["get"],
    post=template_list_create_schema["post"],
)
class ImportTemplateListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        templates = template_service.list_templates(
            workspace_id=workspace_id,
            user=request.user,
            include_inactive=_include_inactive(request),
            jira_connection_id=request.query_params.get("jira_connection_id") or None,
        )
        return Response(ImportTemplateSerializer(templates, many=True).data)

    def post(self, request, workspace_id):
        serializer = ImportTemplateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        template = template_service.create_template(
            workspace_id=workspace_id,
            user=request.user,
            name=data["name"],
            description=data.get("description") or "",
            jira_connection_id=data["jira_connection_id"],
            source_type=data.get("source_type") or "",
            source_id=data.get("source_id"),
            note=data.get("note") or "",
        )
        return Response(ImportTemplateSerializer(template).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=template_detail_schema, patch=template_update_schema)
class ImportTemplateDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        return Response(ImportTemplateSerializer(template).data)

    def patch(self, request, workspace_id, pk):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        serializer = ImportTemplateUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        source_fields_set = "source_type" in data or "source_id" in data
        template = template_service.update_template(
            template=template,
            user=request.user,
            name=data.get("name"),
            description=data.get("description") if "description" in data else None,
            jira_connection_id=data.get("jira_connection_id"),
            source_type=data.get("source_type") if source_fields_set else None,
            source_id=data.get("source_id") if source_fields_set else None,
            source_fields_set=source_fields_set,
        )
        return Response(ImportTemplateSerializer(template).data)


@extend_schema_view(post=template_deactivate_schema)
class ImportTemplateDeactivateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        template = template_service.deactivate_template(template=template, user=request.user)
        return Response(ImportTemplateSerializer(template).data)


@extend_schema_view(post=template_copy_schema)
class ImportTemplateCopyView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        serializer = ImportTemplateCopySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        clone = template_service.copy_template(
            template=template,
            user=request.user,
            name=data["name"],
            description=data.get("description") if "description" in data else None,
            jira_connection_id=data.get("jira_connection_id"),
        )
        return Response(ImportTemplateSerializer(clone).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=version_list_schema, post=version_create_schema)
class TemplateVersionListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        versions = template_service.list_versions(template=template, user=request.user)
        return Response(TemplateVersionSummarySerializer(versions, many=True).data)

    def post(self, request, workspace_id, pk):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        serializer = TemplateVersionCreateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        version = template_service.create_version(
            template=template,
            user=request.user,
            note=data.get("note") or "",
            source_version_id=data.get("source_version_id"),
        )
        return Response(TemplateVersionSerializer(version).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=version_detail_schema, patch=version_update_schema)
class TemplateVersionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        return Response(TemplateVersionSerializer(version).data)

    def patch(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        serializer = TemplateVersionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version = template_service.update_draft_version(
            version=version,
            user=request.user,
            note=serializer.validated_data["note"],
        )
        return Response(TemplateVersionSerializer(version).data)


@extend_schema_view(post=version_publish_schema)
class TemplateVersionPublishView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        body = PublishConfirmSerializer(data=request.data or {})
        body.is_valid(raise_exception=True)
        version = template_service.publish_version(
            version=version,
            user=request.user,
            confirm_migration=body.validated_data.get("confirm_migration", False),
        )
        return Response(TemplateVersionSerializer(version).data)


@extend_schema_view(post=template_migration_schema)
class ImportTemplateMigrationView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        report = migration_report(template=template, user=request.user)
        return Response(MigrationReportSerializer(report).data)


@extend_schema_view(post=template_share_schema)
class ImportTemplateShareView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        serializer = TemplateShareSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        template = marketplace_service.share_template(
            template=template,
            user=request.user,
            featured=serializer.validated_data.get("featured", False),
            recommended=serializer.validated_data.get("recommended", False),
        )
        return Response(ImportTemplateSerializer(template).data)


@extend_schema_view(post=template_unshare_schema)
class ImportTemplateUnshareView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        template = marketplace_service.unshare_template(template=template, user=request.user)
        return Response(ImportTemplateSerializer(template).data)


@extend_schema_view(get=template_library_schema)
class TemplateLibraryListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        templates = marketplace_service.list_library(
            workspace_id=workspace_id,
            user=request.user,
            query=request.query_params.get("q") or "",
            project_key=request.query_params.get("project_key") or "",
        )
        return Response(ImportTemplateSerializer(templates, many=True).data)


@extend_schema_view(post=template_fork_schema)
class ImportTemplateForkView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        serializer = ImportTemplateCopySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        clone = marketplace_service.fork_template(
            template=template,
            user=request.user,
            name=data["name"],
            jira_connection_id=data.get("jira_connection_id"),
        )
        return Response(ImportTemplateSerializer(clone).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=field_hints_schema)
class ConnectionFieldHintsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id):
        payload = issue_type_field_hints(
            workspace_id=workspace_id,
            connection_id=connection_id,
            user=request.user,
        )
        return Response(ConnectionFieldHintsSerializer(payload).data)


@extend_schema_view(put=version_rules_schema)
class TemplateVersionRulesView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        serializer = RulesReplaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version = mapping_service.replace_rules(
            version=version,
            user=request.user,
            rules=serializer.validated_data["rules"],
        )
        return Response(TemplateVersionSerializer(version).data)


@extend_schema_view(post=version_validate_schema)
class TemplateVersionValidateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(
            workspace_id=workspace_id,
            template_id=pk,
            user=request.user,
        )
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        report = validate_template_version(version=version)
        return Response(TemplateValidationSerializer(report).data)


@extend_schema_view(get=transform_catalog_schema)
class TransformCatalogView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        from templates.services.access import require_member

        require_member(workspace_id=workspace_id, user=request.user)
        return Response({"transforms": transform_catalog()})


@extend_schema_view(
    get=lookup_table_list_create_schema["get"],
    post=lookup_table_list_create_schema["post"],
)
class LookupTableListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        tables = lookup_service.list_lookup_tables(workspace_id=workspace_id, user=request.user)
        return Response(LookupTableSerializer(tables, many=True).data)

    def post(self, request, workspace_id):
        serializer = LookupTableWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        table = lookup_service.create_lookup_table(
            workspace_id=workspace_id,
            user=request.user,
            name=data["name"],
            description=data.get("description") or "",
            entries=data.get("entries") or [],
        )
        return Response(LookupTableSerializer(table).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=lookup_table_detail_schema["get"], patch=lookup_table_detail_schema["patch"])
class LookupTableDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        table = lookup_service.get_lookup_table(workspace_id=workspace_id, table_id=pk, user=request.user)
        return Response(LookupTableSerializer(table).data)

    def patch(self, request, workspace_id, pk):
        table = lookup_service.get_lookup_table(workspace_id=workspace_id, table_id=pk, user=request.user)
        serializer = LookupTableUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        table = lookup_service.update_lookup_table(
            table=table,
            user=request.user,
            name=data.get("name"),
            description=data.get("description") if "description" in data else None,
            entries=data.get("entries") if "entries" in data else None,
        )
        return Response(LookupTableSerializer(table).data)


@extend_schema_view(post=lookup_table_deactivate_schema)
class LookupTableDeactivateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        table = lookup_service.get_lookup_table(workspace_id=workspace_id, table_id=pk, user=request.user)
        table = lookup_service.deactivate_lookup_table(table=table, user=request.user)
        return Response(LookupTableSerializer(table).data)


@extend_schema_view(get=version_coverage_schema)
class TemplateVersionCoverageView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        report = field_coverage(version=version, user=request.user)
        return Response(FieldCoverageSerializer(report).data)


@extend_schema_view(post=version_preview_schema)
class TemplateVersionPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        serializer = PreviewRowRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = preview_row(
            version=version,
            user=request.user,
            row=serializer.validated_data["row"],
            rule_id=serializer.validated_data.get("rule_id"),
        )
        return Response(PreviewRowResponseSerializer(payload).data)


@extend_schema_view(post=version_submit_review_schema)
class TemplateVersionSubmitReviewView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        version = review_service.submit_for_review(version=version, user=request.user)
        return Response(TemplateVersionSerializer(version).data)


@extend_schema_view(post=version_review_schema)
class TemplateVersionReviewView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        serializer = ReviewDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version = review_service.decide_review(
            version=version,
            user=request.user,
            decision=serializer.validated_data["decision"],
            comment=serializer.validated_data.get("comment") or "",
            confirm_migration=bool(request.data.get("confirm_migration")),
        )
        return Response(TemplateVersionSerializer(version).data)


@extend_schema_view(post=version_archive_schema)
class TemplateVersionArchiveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        version = review_service.archive_version(version=version, user=request.user)
        return Response(TemplateVersionSerializer(version).data)


@extend_schema_view(
    get=version_comments_schema["get"],
    post=version_comments_schema["post"],
)
class TemplateVersionCommentListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        comments = review_service.list_comments(version=version, user=request.user)
        return Response(ReviewCommentSerializer(comments, many=True).data)

    def post(self, request, workspace_id, pk, version_id):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        version = template_service.get_version(template=template, version_id=version_id, user=request.user)
        serializer = ReviewCommentWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = review_service.add_comment(
            version=version,
            user=request.user,
            body=serializer.validated_data["body"],
        )
        return Response(ReviewCommentSerializer(comment).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=version_compare_schema)
class TemplateVersionCompareView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        template = template_service.get_template(workspace_id=workspace_id, template_id=pk, user=request.user)
        left = request.query_params.get("left")
        right = request.query_params.get("right")
        if not left or not right:
            from core.exceptions import ApiError

            raise ApiError(
                detail="left and right version ids are required.",
                code="VALIDATION_ERROR",
                field_errors={"left": ["Query params left and right are required."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        report = review_service.compare_versions(
            template=template,
            left_id=left,
            right_id=right,
            user=request.user,
        )
        return Response(VersionCompareSerializer(report).data)
