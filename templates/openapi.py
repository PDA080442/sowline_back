"""OpenAPI schema helpers for import template endpoints."""
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema

from core.openapi import (
    API_ERROR_400,
    API_ERROR_401,
    API_ERROR_403,
    API_ERROR_404,
    TRACE_ID_HEADER,
)
from templates.serializers import (
    ConnectionFieldHintsSerializer,
    ImportTemplateCopySerializer,
    ReviewCommentSerializer,
    ReviewCommentWriteSerializer,
    ReviewDecisionSerializer,
    FieldCoverageSerializer,
    PreviewRowRequestSerializer,
    PreviewRowResponseSerializer,
    VersionCompareSerializer,
    LookupTableSerializer,
    LookupTableUpdateSerializer,
    LookupTableWriteSerializer,
    ImportTemplateCreateSerializer,
    ImportTemplateSerializer,
    ImportTemplateUpdateSerializer,
    RulesReplaceSerializer,
    MigrationReportSerializer,
    PublishConfirmSerializer,
    TemplateShareSerializer,
    TemplateValidationSerializer,
    TemplateVersionCreateSerializer,
    TemplateVersionSerializer,
    TemplateVersionSummarySerializer,
    TemplateVersionUpdateSerializer,
)

IMPORT_TEMPLATES_TAG = "Import Templates"

WORKSPACE_ID_PATH = OpenApiParameter(
    name="workspace_id",
    type=str,
    location=OpenApiParameter.PATH,
    description="Workspace UUID. Non-members receive 404 NOT_FOUND.",
)

TEMPLATE_ID_PATH = OpenApiParameter(
    name="id",
    type=str,
    location=OpenApiParameter.PATH,
    description="Import template UUID within the workspace.",
)

CONNECTION_ID_PATH = OpenApiParameter(
    name="connection_id",
    type=str,
    location=OpenApiParameter.PATH,
    description="Jira connection UUID within the workspace.",
)

VERSION_ID_PATH = OpenApiParameter(
    name="version_id",
    type=str,
    location=OpenApiParameter.PATH,
    description="Template version UUID.",
)

template_example = OpenApiExample(
    name="Import template",
    value={
        "id": "770e8400-e29b-41d4-a716-446655440010",
        "workspace_id": "550e8400-e29b-41d4-a716-446655440000",
        "name": "Sprint backlog",
        "description": "Stories and sub-tasks from the planning sheet.",
        "jira_connection_id": "990e8400-e29b-41d4-a716-446655440004",
        "jira_project_key": "PROJ",
        "source_type": "file",
        "source_id": "660e8400-e29b-41d4-a716-446655440001",
        "is_active": True,
        "published_version_id": None,
        "latest_version": {
            "id": "880e8400-e29b-41d4-a716-446655440011",
            "version_number": 1,
            "status": "draft",
            "note": "",
            "based_on_version_number": None,
            "created_by_id": "660e8400-e29b-41d4-a716-446655440001",
            "published_by_id": None,
            "published_at": None,
            "created_at": "2026-08-10T12:00:00.000000Z",
            "updated_at": "2026-08-10T12:00:00.000000Z",
        },
        "created_by_id": "660e8400-e29b-41d4-a716-446655440001",
        "created_at": "2026-08-10T12:00:00.000000Z",
        "updated_at": "2026-08-10T12:00:00.000000Z",
    },
    response_only=True,
)

version_example = OpenApiExample(
    name="Draft version with rules",
    value={
        "id": "880e8400-e29b-41d4-a716-446655440011",
        "template_id": "770e8400-e29b-41d4-a716-446655440010",
        "version_number": 1,
        "status": "draft",
        "note": "Initial mapping",
        "based_on_version_number": None,
        "created_by_id": "660e8400-e29b-41d4-a716-446655440001",
        "published_by_id": None,
        "published_at": None,
        "created_at": "2026-08-10T12:00:00.000000Z",
        "updated_at": "2026-08-10T12:00:00.000000Z",
        "rules": [
            {
                "id": "990e8400-e29b-41d4-a716-446655440012",
                "name": "Story",
                "position": 0,
                "issue_type_id": "10001",
                "issue_type_name": "Story",
                "parent_rule_id": None,
                "key_column": "Key",
                "parent_column": "",
                "row_filter": {"column": "Type", "equals": "Story"},
                "mappings": [
                    {
                        "id": "aa0e8400-e29b-41d4-a716-446655440013",
                        "position": 0,
                        "jira_field_key": "summary",
                        "jira_field_name": "Summary",
                        "source_kind": "column",
                        "config": {"column": "Summary"},
                    }
                ],
            }
        ],
    },
    response_only=True,
)

_AUTH_ERRORS = {401: API_ERROR_401, 403: API_ERROR_403, 404: API_ERROR_404}

template_list_create_schema = {
    "get": extend_schema(
        tags=[IMPORT_TEMPLATES_TAG],
        operation_id="import_template_list",
        summary="List import templates",
        description=(
            "Active templates in the workspace. "
            "Pass include_inactive=true to include deactivated templates. "
            "Optional jira_connection_id filter."
        ),
        parameters=[
            TRACE_ID_HEADER,
            WORKSPACE_ID_PATH,
            OpenApiParameter(
                name="include_inactive",
                type=bool,
                location=OpenApiParameter.QUERY,
                required=False,
            ),
            OpenApiParameter(
                name="jira_connection_id",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Filter by Jira connection UUID.",
            ),
        ],
        responses={200: OpenApiResponse(response=ImportTemplateSerializer(many=True)), **_AUTH_ERRORS},
    ),
    "post": extend_schema(
        tags=[IMPORT_TEMPLATES_TAG],
        operation_id="import_template_create",
        summary="Create import template",
        description=(
            "Creates a template bound to a Jira connection and an initial draft version (v1). "
            "Requires editor, admin, or owner. Viewers receive 403."
        ),
        parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH],
        request=ImportTemplateCreateSerializer,
        responses={
            201: OpenApiResponse(response=ImportTemplateSerializer, examples=[template_example]),
            400: API_ERROR_400,
            **_AUTH_ERRORS,
        },
    ),
}

template_detail_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_detail",
    summary="Get import template",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    responses={
        200: OpenApiResponse(response=ImportTemplateSerializer, examples=[template_example]),
        401: API_ERROR_401,
        404: API_ERROR_404,
    },
)

template_update_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_update",
    summary="Update import template",
    description=(
        "Updates name, description, optional source binding, and Jira connection. "
        "Jira connection is locked after the first published version."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=ImportTemplateUpdateSerializer,
    responses={
        200: OpenApiResponse(response=ImportTemplateSerializer, examples=[template_example]),
        400: API_ERROR_400,
        **_AUTH_ERRORS,
    },
)

template_deactivate_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_deactivate",
    summary="Deactivate import template",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=None,
    responses={
        200: OpenApiResponse(response=ImportTemplateSerializer),
        **_AUTH_ERRORS,
    },
)

template_copy_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_copy",
    summary="Copy import template",
    description=(
        "Creates a new template with a draft v1 cloned from the published version, "
        "or from the latest version when nothing is published. "
        "Optionally retargets another Jira connection in the same workspace."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=ImportTemplateCopySerializer,
    responses={
        201: OpenApiResponse(response=ImportTemplateSerializer, examples=[template_example]),
        400: API_ERROR_400,
        **_AUTH_ERRORS,
    },
)

version_list_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_list",
    summary="List template version history",
    description="Newest version first. Includes draft and every published revision.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    responses={
        200: OpenApiResponse(response=TemplateVersionSummarySerializer(many=True)),
        401: API_ERROR_401,
        404: API_ERROR_404,
    },
)

version_create_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_create",
    summary="Create draft version",
    description=(
        "Opens the next draft, cloning rules from source_version_id or from the latest version. "
        "Returns 409 DRAFT_EXISTS when a draft is already open."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=TemplateVersionCreateSerializer,
    responses={
        201: OpenApiResponse(response=TemplateVersionSerializer, examples=[version_example]),
        400: API_ERROR_400,
        409: API_ERROR_400,
        **_AUTH_ERRORS,
    },
)

version_detail_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_detail",
    summary="Get template version",
    description="Returns the version with rules and field mappings.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    responses={
        200: OpenApiResponse(response=TemplateVersionSerializer, examples=[version_example]),
        401: API_ERROR_401,
        404: API_ERROR_404,
    },
)

version_update_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_update",
    summary="Update draft note",
    description="Only draft versions accept updates. Published versions return 400 VERSION_NOT_EDITABLE.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    request=TemplateVersionUpdateSerializer,
    responses={
        200: OpenApiResponse(response=TemplateVersionSerializer),
        400: API_ERROR_400,
        **_AUTH_ERRORS,
    },
)

template_migration_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_migration_report",
    summary="Migration report after Jira metadata changes",
    description=(
        "Compares the metadata snapshot stored when the current version was published "
        "with the metadata cached now. Critical issues set compatibility_status to incompatible "
        "and block the next publish until confirm_migration=true."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=None,
    responses={200: OpenApiResponse(response=MigrationReportSerializer), 400: API_ERROR_400, **_AUTH_ERRORS},
)

template_share_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_share",
    summary="Publish template into the workspace library",
    description="Requires a published version. Featured and recommended flags are admin-only.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=TemplateShareSerializer,
    responses={200: OpenApiResponse(response=ImportTemplateSerializer), 400: API_ERROR_400, **_AUTH_ERRORS},
)

template_unshare_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_unshare",
    summary="Remove template from the workspace library",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=None,
    responses={200: OpenApiResponse(response=ImportTemplateSerializer), **_AUTH_ERRORS},
)

template_library_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_library",
    summary="List shared templates",
    parameters=[
        TRACE_ID_HEADER,
        WORKSPACE_ID_PATH,
        OpenApiParameter(name="q", type=str, location=OpenApiParameter.QUERY, required=False),
        OpenApiParameter(name="project_key", type=str, location=OpenApiParameter.QUERY, required=False),
    ],
    responses={200: OpenApiResponse(response=ImportTemplateSerializer(many=True)), 401: API_ERROR_401, 404: API_ERROR_404},
)

template_fork_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_fork",
    summary="Fork a shared template",
    description="Creates a private draft copy and keeps forked_from pointing at the shared template.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=ImportTemplateCopySerializer,
    responses={201: OpenApiResponse(response=ImportTemplateSerializer), 400: API_ERROR_400, **_AUTH_ERRORS},
)

version_coverage_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_coverage",
    summary="Field coverage report",
    description=(
        "Shows which required Jira fields are mapped, which snapshot rows match each rule, "
        "and high-risk spots: unmapped required fields, values that are always empty, "
        "rules that never match, and constant/default fallbacks."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    responses={200: OpenApiResponse(response=FieldCoverageSerializer), 401: API_ERROR_401, 404: API_ERROR_404},
)

version_preview_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_preview_row",
    summary="Preview one source row",
    description=(
        "Applies the template version to a single row and returns the Jira field values "
        "plus an explain trace of each transform step. Rows that match no rule return matched=false. "
        "Pass rule_id to force one rule even when the row filter does not match."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    request=PreviewRowRequestSerializer,
    responses={
        200: OpenApiResponse(response=PreviewRowResponseSerializer),
        400: API_ERROR_400,
        401: API_ERROR_401,
        404: API_ERROR_404,
    },
)

version_submit_review_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_submit_review",
    summary="Submit draft for review",
    description="Moves a valid draft to in_review. Editors cannot publish directly.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    request=None,
    responses={200: OpenApiResponse(response=TemplateVersionSerializer), 400: API_ERROR_400, **_AUTH_ERRORS},
)

version_review_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_review",
    summary="Approve or reject a version",
    description="Admin only. approved publishes the version and stores a rules snapshot. rejected returns it to draft and requires a comment.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    request=ReviewDecisionSerializer,
    responses={200: OpenApiResponse(response=TemplateVersionSerializer), 400: API_ERROR_400, **_AUTH_ERRORS},
)

version_archive_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_archive",
    summary="Archive a published version",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    request=None,
    responses={200: OpenApiResponse(response=TemplateVersionSerializer), 400: API_ERROR_400, **_AUTH_ERRORS},
)

version_comments_schema = {
    "get": extend_schema(
        tags=[IMPORT_TEMPLATES_TAG],
        operation_id="import_template_version_comments",
        summary="List review comments",
        parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
        responses={200: OpenApiResponse(response=ReviewCommentSerializer(many=True)), 401: API_ERROR_401, 404: API_ERROR_404},
    ),
    "post": extend_schema(
        tags=[IMPORT_TEMPLATES_TAG],
        operation_id="import_template_version_comment_create",
        summary="Add review comment",
        parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
        request=ReviewCommentWriteSerializer,
        responses={201: OpenApiResponse(response=ReviewCommentSerializer), 400: API_ERROR_400, **_AUTH_ERRORS},
    ),
}

version_compare_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_compare",
    summary="Compare two template versions",
    description="Diff rules, parent links and field mappings. Published versions compare the snapshot taken at publish time.",
    parameters=[
        TRACE_ID_HEADER,
        WORKSPACE_ID_PATH,
        TEMPLATE_ID_PATH,
        OpenApiParameter(name="left", type=str, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter(name="right", type=str, location=OpenApiParameter.QUERY, required=True),
    ],
    responses={200: OpenApiResponse(response=VersionCompareSerializer), 400: API_ERROR_400, 401: API_ERROR_401, 404: API_ERROR_404},
)

transform_catalog_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="transform_catalog",
    summary="List transform operations",
    description="Catalog of reusable value transforms: trim, concat, split, normalize, default, fallback, enum mapping, lookup.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH],
    responses={200: OpenApiResponse(description="Transform catalog."), 401: API_ERROR_401, 404: API_ERROR_404},
)

lookup_table_list_create_schema = {
    "get": extend_schema(
        tags=[IMPORT_TEMPLATES_TAG],
        operation_id="lookup_table_list",
        summary="List lookup tables",
        parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH],
        responses={200: OpenApiResponse(response=LookupTableSerializer(many=True)), 401: API_ERROR_401, 404: API_ERROR_404},
    ),
    "post": extend_schema(
        tags=[IMPORT_TEMPLATES_TAG],
        operation_id="lookup_table_create",
        summary="Create lookup table",
        parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH],
        request=LookupTableWriteSerializer,
        responses={
            201: OpenApiResponse(response=LookupTableSerializer),
            400: API_ERROR_400,
            **_AUTH_ERRORS,
        },
    ),
}

lookup_table_detail_schema = {
    "get": extend_schema(
        tags=[IMPORT_TEMPLATES_TAG],
        operation_id="lookup_table_detail",
        summary="Get lookup table",
        parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
        responses={200: OpenApiResponse(response=LookupTableSerializer), 401: API_ERROR_401, 404: API_ERROR_404},
    ),
    "patch": extend_schema(
        tags=[IMPORT_TEMPLATES_TAG],
        operation_id="lookup_table_update",
        summary="Update lookup table",
        description="Replaces entries when the entries field is sent.",
        parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
        request=LookupTableUpdateSerializer,
        responses={200: OpenApiResponse(response=LookupTableSerializer), 400: API_ERROR_400, **_AUTH_ERRORS},
    ),
}

lookup_table_deactivate_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="lookup_table_deactivate",
    summary="Deactivate lookup table",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH],
    request=None,
    responses={200: OpenApiResponse(response=LookupTableSerializer), **_AUTH_ERRORS},
)

field_hints_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="jira_connection_field_hints",
    summary="Required and optional fields per issue type",
    description=(
        "Returns Jira issue types for the connection with required and optional fields "
        "from the cached metadata. Sub-tasks include a note that a parent rule is required. "
        "Empty issue_types means metadata has not been synced yet."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, CONNECTION_ID_PATH],
    responses={
        200: OpenApiResponse(response=ConnectionFieldHintsSerializer),
        401: API_ERROR_401,
        404: API_ERROR_404,
    },
)

version_rules_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_replace_rules",
    summary="Replace draft rules and field mappings",
    description=(
        "Replaces every rule on a draft version. "
        "source_kind is one of column, constant, concat, lookup, fallback, default, enum_mapping. "
        "Parent links use parent_client_key. Published versions return 400 VERSION_NOT_EDITABLE."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    request=RulesReplaceSerializer,
    responses={
        200: OpenApiResponse(response=TemplateVersionSerializer, examples=[version_example]),
        400: API_ERROR_400,
        **_AUTH_ERRORS,
    },
)

version_validate_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_validate",
    summary="Validate template version",
    description=(
        "Checks issue types, parent hierarchy, required Jira fields and unsupported field types "
        "against cached project metadata. errors block publish and dry-run; warnings do not. "
        "Returns 200 even when the template is invalid."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    request=None,
    responses={
        200: OpenApiResponse(response=TemplateValidationSerializer),
        401: API_ERROR_401,
        404: API_ERROR_404,
    },
)

version_publish_schema = extend_schema(
    tags=[IMPORT_TEMPLATES_TAG],
    operation_id="import_template_version_publish",
    summary="Publish draft version",
    description=(
        "Marks the draft as published and points the template at it. "
        "Older published versions remain in history. "
        "Returns 400 TEMPLATE_INVALID when validation reports errors."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, TEMPLATE_ID_PATH, VERSION_ID_PATH],
    request=None,
    responses={
        200: OpenApiResponse(response=TemplateVersionSerializer, examples=[version_example]),
        400: API_ERROR_400,
        **_AUTH_ERRORS,
    },
)
