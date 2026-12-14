"""Thin DRF views for import templates and versions."""
from drf_spectacular.utils import extend_schema_view
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from templates.openapi import (
    template_copy_schema,
    template_deactivate_schema,
    template_detail_schema,
    template_list_create_schema,
    template_update_schema,
    version_create_schema,
    version_detail_schema,
    version_list_schema,
    version_publish_schema,
    field_hints_schema,
    version_rules_schema,
    version_update_schema,
    version_validate_schema,
)
from templates.serializers import (
    ConnectionFieldHintsSerializer,
    ImportTemplateCopySerializer,
    RulesReplaceSerializer,
    TemplateValidationSerializer,
    ImportTemplateCreateSerializer,
    ImportTemplateSerializer,
    ImportTemplateUpdateSerializer,
    TemplateVersionCreateSerializer,
    TemplateVersionSerializer,
    TemplateVersionSummarySerializer,
    TemplateVersionUpdateSerializer,
)
from templates.services import mapping as mapping_service
from templates.services.hints import issue_type_field_hints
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
        version = template_service.publish_version(version=version, user=request.user)
        return Response(TemplateVersionSerializer(version).data)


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
