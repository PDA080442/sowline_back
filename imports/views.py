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
from imports.models import PublishWindow
from imports.serializers import (
    ImportJobCreateSerializer,
    ImportJobProgressSerializer,
    PublishWindowSerializer,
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
from imports.services.access import require_editor, require_member
from imports.services import diff as diff_service
from imports.services import dry_run as dry_run_service
from imports.services import publish as publish_service


class DiscussionCommentListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        from imports.models import DiscussionComment

        workspace = require_member(workspace_id=workspace_id, user=request.user)
        target_type = request.query_params.get("target_type") or ""
        target_id = request.query_params.get("target_id") or ""
        qs = DiscussionComment.objects.filter(workspace=workspace)
        if target_type:
            qs = qs.filter(target_type=target_type)
        if target_id:
            qs = qs.filter(target_id=target_id)
        return Response(
            [
                {
                    "id": str(comment.id),
                    "target_type": comment.target_type,
                    "target_id": str(comment.target_id),
                    "author_id": str(comment.author_id) if comment.author_id else None,
                    "body": comment.body,
                    "created_at": comment.created_at,
                }
                for comment in qs.order_by("created_at")
            ],
        )

    def post(self, request, workspace_id):
        from imports.models import DiscussionComment

        workspace = require_member(workspace_id=workspace_id, user=request.user)
        require_editor(user=request.user, workspace=workspace, action="comment")
        target_type = request.data.get("target_type")
        target_id = request.data.get("target_id")
        body = (request.data.get("body") or "").strip()
        if target_type not in {"template", "import_job"} or not target_id or not body:
            from core.exceptions import ApiError

            raise ApiError(
                detail="target_type, target_id and body are required.",
                code="VALIDATION_ERROR",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        comment = DiscussionComment.objects.create(
            workspace=workspace,
            target_type=target_type,
            target_id=target_id,
            author=request.user,
            body=body,
        )
        return Response(
            {
                "id": str(comment.id),
                "target_type": comment.target_type,
                "target_id": str(comment.target_id),
                "author_id": str(comment.author_id),
                "body": comment.body,
                "created_at": comment.created_at,
            },
            status=status.HTTP_201_CREATED,
        )


class EditLockView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        from imports.services.locks import acquire_for_api

        target_type = request.data.get("target_type")
        target_id = request.data.get("target_id")
        if target_type not in {"template", "import_job"} or not target_id:
            from core.exceptions import ApiError

            raise ApiError(
                detail="target_type and target_id are required.",
                code="VALIDATION_ERROR",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        lock = acquire_for_api(
            workspace_id=workspace_id,
            user=request.user,
            target_type=target_type,
            target_id=target_id,
            ttl_seconds=int(request.data.get("ttl_seconds") or 300),
        )
        return Response(
            {
                "id": str(lock.id),
                "target_type": lock.target_type,
                "target_id": str(lock.target_id),
                "locked_by_id": str(lock.locked_by_id),
                "expires_at": lock.expires_at,
            },
            status=status.HTTP_201_CREATED,
        )

    def delete(self, request, workspace_id):
        from imports.services.access import require_member
        from imports.services.locks import release_lock

        workspace = require_member(workspace_id=workspace_id, user=request.user)
        release_lock(
            workspace=workspace,
            target_type=request.data.get("target_type") or "",
            target_id=request.data.get("target_id"),
            user=request.user,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ImportHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        from imports.services.history import import_history

        rows = import_history(
            workspace_id=workspace_id,
            user=request.user,
            kind=request.query_params.get("kind") or "",
            status=request.query_params.get("status") or "",
            template_id=request.query_params.get("template_id") or None,
            actor_id=request.query_params.get("actor_id") or None,
        )
        return Response(rows)


class PublishWindowListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        workspace = require_member(workspace_id=workspace_id, user=request.user)
        windows = PublishWindow.objects.filter(workspace=workspace)
        return Response(PublishWindowSerializer(windows, many=True).data)

    def post(self, request, workspace_id):
        workspace = require_member(workspace_id=workspace_id, user=request.user)
        require_editor(user=request.user, workspace=workspace, action="create_publish_window")
        body = PublishWindowSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        window = PublishWindow.objects.create(
            workspace=workspace,
            connection_id=data.get("connection_id"),
            timezone=data.get("timezone") or "UTC",
            days_of_week=data.get("days_of_week") if data.get("days_of_week") is not None else list(range(7)),
            start_minute=data.get("start_minute", 0),
            end_minute=data.get("end_minute", 1440),
            requests_per_window=data.get("requests_per_window", 20),
            window_seconds=data.get("window_seconds", 1.0),
            enabled=data.get("enabled", True),
        )
        return Response(PublishWindowSerializer(window).data, status=status.HTTP_201_CREATED)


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
class ImportJobDuplicatesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, pk):
        from imports.services.duplicates import duplicate_report

        report = duplicate_report(workspace_id=workspace_id, job_id=pk, user=request.user)
        return Response(report)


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
            block_duplicates=body.validated_data.get("block_duplicates", False),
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


class WorkspaceSlaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        from core.exceptions import ApiError
        from imports.services.sla import sla_report

        workspace = require_member(workspace_id=workspace_id, user=request.user)
        raw = request.query_params.get("window_days", "30")
        try:
            window_days = int(raw)
        except (TypeError, ValueError):
            window_days = 0
        if window_days < 1 or window_days > 90:
            raise ApiError(
                detail="window_days must be between 1 and 90.",
                code="VALIDATION_ERROR",
                status_code=status.HTTP_400_BAD_REQUEST,
                field_errors={"window_days": ["Must be between 1 and 90."]},
            )
        return Response(sla_report(workspace=workspace, window_days=window_days))
