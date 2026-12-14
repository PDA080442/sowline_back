"""OpenAPI helpers for import jobs."""
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema

from core.openapi import API_ERROR_400, API_ERROR_401, API_ERROR_403, API_ERROR_404, TRACE_ID_HEADER
from imports.serializers import (
    ImportJobCreateSerializer,
    ImportJobSerializer,
    ImportRowSerializer,
    ImportValidationErrorSerializer,
    PublishPlanItemSerializer,
)

IMPORTS_TAG = "Import Jobs"

WORKSPACE_ID_PATH = OpenApiParameter(
    name="workspace_id",
    type=str,
    location=OpenApiParameter.PATH,
    description="Workspace UUID. Non-members receive 404.",
)
JOB_ID_PATH = OpenApiParameter(
    name="id",
    type=str,
    location=OpenApiParameter.PATH,
    description="Import job UUID.",
)

import_job_list_create_schema = {
    "get": extend_schema(
        tags=[IMPORTS_TAG],
        operation_id="import_job_list",
        summary="List import jobs",
        parameters=[
            TRACE_ID_HEADER,
            WORKSPACE_ID_PATH,
            OpenApiParameter(name="template_id", type=str, location=OpenApiParameter.QUERY, required=False),
        ],
        responses={200: OpenApiResponse(response=ImportJobSerializer(many=True)), 401: API_ERROR_401, 404: API_ERROR_404},
    ),
    "post": extend_schema(
        tags=[IMPORTS_TAG],
        operation_id="import_job_create",
        summary="Start a dry-run",
        description=(
            "Builds a publish plan from a template version and a frozen source snapshot. "
            "Does not write to Jira. Defaults to the published version and the source's active snapshot. "
            "Critical template errors return 400 TEMPLATE_INVALID. "
            "Running the endpoint again creates a new job."
        ),
        parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH],
        request=ImportJobCreateSerializer,
        responses={
            202: OpenApiResponse(response=ImportJobSerializer),
            400: API_ERROR_400,
            401: API_ERROR_401,
            403: API_ERROR_403,
            404: API_ERROR_404,
        },
    ),
}

import_job_detail_schema = extend_schema(
    tags=[IMPORTS_TAG],
    operation_id="import_job_detail",
    summary="Get import job",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, JOB_ID_PATH],
    responses={200: OpenApiResponse(response=ImportJobSerializer), 401: API_ERROR_401, 404: API_ERROR_404},
)

import_job_rows_schema = extend_schema(
    tags=[IMPORTS_TAG],
    operation_id="import_job_rows",
    summary="List mapped rows",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, JOB_ID_PATH],
    responses={200: OpenApiResponse(response=ImportRowSerializer(many=True)), 401: API_ERROR_401, 404: API_ERROR_404},
)

import_job_plan_schema = extend_schema(
    tags=[IMPORTS_TAG],
    operation_id="import_job_plan",
    summary="Get publish plan",
    description="Parents are ordered before children. Each item is a future Jira issue.",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, JOB_ID_PATH],
    responses={200: OpenApiResponse(response=PublishPlanItemSerializer(many=True)), 401: API_ERROR_401, 404: API_ERROR_404},
)

import_job_diff_schema = extend_schema(
    tags=[IMPORTS_TAG],
    operation_id="import_job_diff",
    summary="Diff and cost estimate before publish",
    description=(
        "Classifies each plan item as create, update or skip by looking up the import fingerprint. "
        "estimated_requests counts creates, updates and follow-up link calls. "
        "estimated_seconds assumes 0.35s per Jira request."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, JOB_ID_PATH],
    responses={200: OpenApiResponse(description="Publish diff."), 401: API_ERROR_401, 404: API_ERROR_404},
)

import_job_rerun_schema = extend_schema(
    tags=[IMPORTS_TAG],
    operation_id="import_job_rerun",
    summary="Rerun failed rows or a selected slice of a publish",
    description=(
        "Creates a new publish job that contains only the failed plan items, "
        "or the plan_item_ids you pass. Successful items keep their idempotency binding."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, JOB_ID_PATH],
    request=None,
    responses={202: OpenApiResponse(response=ImportJobSerializer), 400: API_ERROR_400, **{
        401: API_ERROR_401, 403: API_ERROR_403, 404: API_ERROR_404,
    }},
)

import_job_publish_schema = extend_schema(
    tags=[IMPORTS_TAG],
    operation_id="import_job_publish",
    summary="Publish a dry-run plan to Jira",
    description=(
        "Creates a publish job from a succeeded dry-run. "
        "Each plan item has a stable idempotency key; a second publish reuses the Jira issue "
        "and does not create a duplicate. 429 and 5xx are retried with exponential backoff. "
        "Rows that failed dry-run validation are skipped. Partial success is status partial."
    ),
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, JOB_ID_PATH],
    request=None,
    responses={
        202: OpenApiResponse(response=ImportJobSerializer),
        400: API_ERROR_400,
        401: API_ERROR_401,
        403: API_ERROR_403,
        404: API_ERROR_404,
    },
)

import_job_errors_schema = extend_schema(
    tags=[IMPORTS_TAG],
    operation_id="import_job_errors",
    summary="List dry-run errors and warnings",
    parameters=[TRACE_ID_HEADER, WORKSPACE_ID_PATH, JOB_ID_PATH],
    responses={
        200: OpenApiResponse(response=ImportValidationErrorSerializer(many=True)),
        401: API_ERROR_401,
        404: API_ERROR_404,
    },
)
