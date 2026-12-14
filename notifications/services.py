"""In-app notifications plus an email copy. Tests use the locmem email backend."""
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from notifications.models import Notification


def notify(*, user, workspace=None, kind: str, title: str, body: str, payload: dict | None = None, send_email: bool = True) -> Notification:
    note = Notification.objects.create(
        user=user,
        workspace=workspace,
        kind=kind,
        title=title,
        body=body,
        payload=payload or {},
    )
    if send_email and getattr(user, "email", ""):
        send_mail(
            subject=title,
            message=body,
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@sowline.local"),
            recipient_list=[user.email],
            fail_silently=True,
        )
    return note


def notify_job(job, *, kind: str, title: str, body: str) -> Notification | None:
    """Notify the user who started an import job. No-op when the job has no actor."""
    if not getattr(job, "triggered_by_id", None):
        return None
    summary = job.summary if isinstance(getattr(job, "summary", None), dict) else {}
    return notify(
        user=job.triggered_by,
        workspace=job.workspace,
        kind=kind,
        title=title,
        body=body,
        payload={
            "job_id": str(job.id),
            "job_kind": job.kind,
            "status": job.status,
            "summary": summary,
        },
    )


def unread_for(*, user):
    return list(Notification.objects.filter(user=user, read_at__isnull=True).order_by("-created_at")[:100])


def mark_read(*, user, notification_id) -> Notification | None:
    note = Notification.objects.filter(pk=notification_id, user=user).first()
    if note and note.read_at is None:
        note.read_at = timezone.now()
        note.save(update_fields=["read_at"])
    return note
