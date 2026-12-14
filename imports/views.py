"""DRF views for dry-run import jobs."""
from drf_spectacular.utils import extend_schema_view
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from imports.models import ImportValidationError, PublishPlanItem
from imports.openapi import (
    import_job_detail_schema,
    import_job_diff_schema,
    import_job_errors_schema,
    import_job_list_create_schema,
    import_job_plan_schema,
    import_job_rerun_schema,
    import_job_publish_schema,
    import_job_rows_schema,
)
from imports.schedules import create_schedule, list_schedules
from imports.serializers import (
    ImportJobCreateSerializer,
    ImportJobProgressSerializer,
    ImportScheduleCreateSerializer,
    ImportScheduleSerializer,
    PublishDiffSerializer,
    RerunRequestSerializer,
    PublishRequestSerializer,
    ImportJobSerializer,
    ImportRowSerializer,
    ImportValidationErrorSerializer,
    PublishPlanItemSerializer,
)
from imports.services import diff as diff_service
from imports.services import dry_run as dry_run_service
from imports.services import publish as publish_service


class ImportScheduleListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        schedules = list_schedules(workspace_id=workspace_id, user=request.user)
        return Response(ImportScheduleSerializer(schedules, many=True).data)

    def post(self, request, workspace_id):
        body = ImportScheduleCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        schedule = create_schedule(
            workspace_id=workspace_id,
            user=request.user,
            template_id=data["template_id"],
            trigger=data["trigger"],
            interval_minutes=data.get("interval_minutes") or 60,
            run_publish=data.get("run_publish", False),
        )
        return Response(ImportScheduleSerializer(schedule).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=import_job_list_create_schema["get"], post=import_job_list_create_schema["post"])
class ImportJobListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        jobs = dry_run_service.list_jobs(
            workspace_id=workspace_id,
            user=request.user,
            template_id=request.query_params.get("template_id") or None,
        )
        return Response(ImportJobSerializer(jobs, many=True).data)

    def post(self, request, workspace_id):
        serializer = ImportJobCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        job = dry_run_service.start_dry_run(
            workspace_id=workspace_id,
            user=request.user,
            template_id=data["template_id"],
            version_id=data.get("version_id"),
            snapshot_id=data.get("snapshot_id"),
        )
        return Response(ImportJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)


@extend_schema_view(get=import_job_detail_schema)
class ImportJobDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        job = dry_run_service.get_job(workspace_id=workspace_id, job_id=pk, user=request.user)
        return Response(ImportJobSerializer(job).data)


@extend_schema_view(get=import_job_rows_schema)
class ImportJobRowsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        job = dry_run_service.get_job(workspace_id=workspace_id, job_id=pk, user=request.user)
        rows = job.rows.all().order_by("row_index")
        return Response(ImportRowSerializer(rows, many=True).data)


@extend_schema_view(get=import_job_plan_schema)
class ImportJobPlanView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        job = dry_run_service.get_job(workspace_id=workspace_id, job_id=pk, user=request.user)
        items = PublishPlanItem.objects.filter(job=job).select_related("row", "parent_item").order_by("sort_order")
        return Response(PublishPlanItemSerializer(items, many=True).data)


@extend_schema_view(get=import_job_errors_schema)
class ImportJobErrorsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        job = dry_run_service.get_job(workspace_id=workspace_id, job_id=pk, user=request.user)
        errors = ImportValidationError.objects.filter(job=job).select_related("row")
        return Response(ImportValidationErrorSerializer(errors, many=True).data)


@extend_schema_view(get=import_job_diff_schema)
class ImportJobDiffView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        report = diff_service.build_diff(workspace_id=workspace_id, job_id=pk, user=request.user)
        return Response(PublishDiffSerializer(report).data)


class ImportJobProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        job = dry_run_service.get_job(workspace_id=workspace_id, job_id=pk, user=request.user)
        errors = ImportValidationError.objects.filter(job=job).select_related("row")
        total = job.progress_total or 0
        percent = 100 if job.status in {"succeeded", "partial", "failed", "cancelled"} and total == 0 else 0
        if total:
            percent = min(100, int(job.progress_current * 100 / total))
        payload = {
            "id": job.id,
            "status": job.status,
            "stage": job.stage,
            "progress_current": job.progress_current,
            "progress_total": total,
            "percent": percent,
            "cancellable": job.status in {"queued", "running"},
            "errors": errors,
        }
        return Response(ImportJobProgressSerializer(payload).data)


class ImportJobCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        job = dry_run_service.cancel_job(workspace_id=workspace_id, job_id=pk, user=request.user)
        return Response(ImportJobSerializer(job).data)


@extend_schema_view(post=import_job_publish_schema)
class ImportJobPublishView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        body = PublishRequestSerializer(data=request.data or {})
        body.is_valid(raise_exception=True)
        job = publish_service.start_publish(
            workspace_id=workspace_id,
            user=request.user,
            dry_run_job_id=pk,
            strategy=body.validated_data.get("strategy") or "upsert",
            sandbox_project_key=body.validated_data.get("sandbox_project_key") or "",
        )
        return Response(ImportJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)


@extend_schema_view(post=import_job_rerun_schema)
class ImportJobRerunView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, pk):
        body = RerunRequestSerializer(data=request.data or {})
        body.is_valid(raise_exception=True)
        job = publish_service.start_rerun(
            workspace_id=workspace_id,
            user=request.user,
            job_id=pk,
            failed_only=body.validated_data.get("failed_only", False),
            plan_item_ids=body.validated_data.get("plan_item_ids"),
        )
        return Response(ImportJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)
