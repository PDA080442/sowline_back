"""Workspace template library: share, search and fork."""
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts.models import User
from audit.services.log_action import log_action
from core.exceptions import ApiError
from templates.models import CompatibilityStatus, ImportTemplate, LibraryStatus
from templates.services.access import require_editor, require_member
from templates.services.templates import copy_template, get_template
from templates.services.validation import validate_template_version
from tenants.services.membership import user_has_admin_role


def _refresh_compatibility(template: ImportTemplate) -> None:
    version = template.published_version
    if version is None:
        template.compatibility_status = CompatibilityStatus.UNKNOWN
        return
    report = validate_template_version(version=version)
    template.compatibility_status = (
        CompatibilityStatus.COMPATIBLE if report["valid"] else CompatibilityStatus.INCOMPATIBLE
    )
    template.last_validated_at = timezone.now()


@transaction.atomic
def share_template(*, template: ImportTemplate, user: User, featured: bool = False, recommended: bool = False) -> ImportTemplate:
    require_editor(user=user, workspace=template.workspace, action="share_template")
    if not template.is_active:
        raise ApiError(
            detail="Deactivated templates cannot be shared.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if template.published_version_id is None:
        raise ApiError(
            detail="Publish a version before sharing the template.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if (featured or recommended) and not user_has_admin_role(user=user, workspace=template.workspace):
        raise ApiError(
            detail="Only an admin can mark a template featured or recommended.",
            code="FORBIDDEN",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    template.library_status = LibraryStatus.SHARED
    if user_has_admin_role(user=user, workspace=template.workspace):
        template.is_featured = featured
        template.is_recommended = recommended
    _refresh_compatibility(template)
    template.save(
        update_fields=[
            "library_status",
            "is_featured",
            "is_recommended",
            "compatibility_status",
            "last_validated_at",
            "updated_at",
        ],
    )
    log_action(
        action="import_template.share",
        entity_type="import_template",
        entity_id=str(template.id),
        actor=user,
        payload={"library_status": template.library_status},
    )
    return get_template(workspace_id=template.workspace_id, template_id=template.id, user=user)


@transaction.atomic
def unshare_template(*, template: ImportTemplate, user: User) -> ImportTemplate:
    require_editor(user=user, workspace=template.workspace, action="unshare_template")
    template.library_status = LibraryStatus.PRIVATE
    template.is_featured = False
    template.is_recommended = False
    template.save(update_fields=["library_status", "is_featured", "is_recommended", "updated_at"])
    log_action(
        action="import_template.unshare",
        entity_type="import_template",
        entity_id=str(template.id),
        actor=user,
        payload={},
    )
    return get_template(workspace_id=template.workspace_id, template_id=template.id, user=user)


def list_library(*, workspace_id, user: User, query: str = "", project_key: str = ""):
    workspace = require_member(workspace_id=workspace_id, user=user)
    qs = (
        ImportTemplate.objects.filter(
            workspace=workspace,
            is_active=True,
            library_status=LibraryStatus.SHARED,
        )
        .select_related("jira_connection", "published_version", "created_by", "forked_from")
        .prefetch_related("versions")
    )
    if query:
        qs = qs.filter(name__icontains=query.strip())
    if project_key:
        qs = qs.filter(jira_connection__project_key__iexact=project_key.strip())
    return list(qs.order_by("-is_featured", "-is_recommended", "name"))


@transaction.atomic
def fork_template(*, template: ImportTemplate, user: User, name: str, jira_connection_id=None) -> ImportTemplate:
    if template.library_status != LibraryStatus.SHARED or not template.is_active:
        raise ApiError(
            detail="Only a shared template can be forked from the library.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    clone = copy_template(
        template=template,
        user=user,
        name=name,
        jira_connection_id=jira_connection_id,
    )
    clone.forked_from = template
    clone.forked_from_version = template.published_version
    clone.library_status = LibraryStatus.PRIVATE
    clone.save(update_fields=["forked_from", "forked_from_version", "library_status", "updated_at"])
    log_action(
        action="import_template.fork",
        entity_type="import_template",
        entity_id=str(clone.id),
        actor=user,
        payload={"forked_from": str(template.id)},
    )
    return get_template(workspace_id=clone.workspace_id, template_id=clone.id, user=user)
