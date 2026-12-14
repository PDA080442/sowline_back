"""CRUD, draft/published versions and copy for import templates."""
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework import status

from accounts.models import User
from audit.services.log_action import log_action
from core.exceptions import ApiError
from core.logging import get_logger
from jira.models import JiraConnection
from sources.models import GoogleSheetSource, SourceFile
from templates.constants import SOURCE_TYPE_FILE, SOURCE_TYPE_GOOGLE
from templates.models import (
    ImportTemplate,
    TemplateFieldMapping,
    TemplateRule,
    TemplateVersion,
    TemplateVersionStatus,
)
from templates.services.access import require_editor, require_member

logger = get_logger("templates.catalog")


def _audit(action: str, template: ImportTemplate, user: User, extra: dict | None = None) -> None:
    payload = {
        "template_id": str(template.id),
        "workspace_id": str(template.workspace_id),
        "name": template.name,
        "jira_connection_id": str(template.jira_connection_id),
    }
    if extra:
        payload.update(extra)
    log_action(
        action=action,
        entity_type="import_template",
        entity_id=str(template.id),
        actor=user,
        payload=payload,
    )


def _get_connection(*, workspace, connection_id) -> JiraConnection:
    try:
        connection = JiraConnection.objects.get(pk=connection_id, workspace=workspace)
    except JiraConnection.DoesNotExist as exc:
        raise ApiError(
            detail="Jira connection not found in this workspace.",
            code="VALIDATION_ERROR",
            field_errors={"jira_connection_id": ["Jira connection not found in this workspace."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    if not connection.is_active:
        raise ApiError(
            detail="Jira connection is deactivated.",
            code="VALIDATION_ERROR",
            field_errors={"jira_connection_id": ["Jira connection is deactivated."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return connection


def _assert_source(*, workspace, source_type: str, source_id) -> None:
    if not source_type and not source_id:
        return
    if not source_type or not source_id:
        raise ApiError(
            detail="source_type and source_id must be provided together.",
            code="VALIDATION_ERROR",
            field_errors={"source_id": ["Provide both source_type and source_id, or neither."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if source_type == SOURCE_TYPE_FILE:
        exists = SourceFile.objects.filter(pk=source_id, workspace=workspace, is_active=True).exists()
        label = "Source file"
    elif source_type == SOURCE_TYPE_GOOGLE:
        exists = GoogleSheetSource.objects.filter(pk=source_id, workspace=workspace, is_active=True).exists()
        label = "Google Sheet source"
    else:
        raise ApiError(
            detail="Unsupported source type.",
            code="VALIDATION_ERROR",
            field_errors={"source_type": ["Supported values: file, google."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if not exists:
        raise ApiError(
            detail=f"{label} not found in this workspace.",
            code="VALIDATION_ERROR",
            field_errors={"source_id": [f"{label} not found in this workspace."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )


def _assert_unique_name(*, workspace, name: str, exclude_id=None) -> None:
    qs = ImportTemplate.objects.filter(workspace=workspace, name=name, is_active=True)
    if exclude_id is not None:
        qs = qs.exclude(pk=exclude_id)
    if qs.exists():
        raise ApiError(
            detail="An active template with this name already exists.",
            code="VALIDATION_ERROR",
            field_errors={"name": ["An active template with this name already exists."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )


def _version_qs():
    return TemplateVersion.objects.select_related(
        "created_by",
        "published_by",
        "template__workspace",
        "template__jira_connection",
    ).prefetch_related(
        "rules__mappings",
        "rules__parent_rule",
    )


def get_template(*, workspace_id, template_id, user: User) -> ImportTemplate:
    workspace = require_member(workspace_id=workspace_id, user=user)
    try:
        return (
            ImportTemplate.objects.select_related(
                "jira_connection",
                "published_version",
                "created_by",
            )
            .prefetch_related("versions")
            .get(pk=template_id, workspace=workspace)
        )
    except ImportTemplate.DoesNotExist as exc:
        raise ApiError(
            detail="Import template not found.",
            code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc


def list_templates(*, workspace_id, user: User, include_inactive: bool = False, jira_connection_id=None):
    workspace = require_member(workspace_id=workspace_id, user=user)
    qs = (
        ImportTemplate.objects.filter(workspace=workspace)
        .select_related("jira_connection", "published_version", "created_by")
        .prefetch_related("versions")
    )
    if not include_inactive:
        qs = qs.filter(is_active=True)
    if jira_connection_id:
        qs = qs.filter(jira_connection_id=jira_connection_id)
    return list(qs.order_by("-created_at"))


def latest_version(template: ImportTemplate) -> TemplateVersion | None:
    cache = getattr(template, "_prefetched_objects_cache", {})
    if "versions" in cache:
        versions = list(template.versions.all())
        if not versions:
            return None
        return max(versions, key=lambda item: item.version_number)
    return template.versions.order_by("-version_number").first()


@transaction.atomic
def create_template(
    *,
    workspace_id,
    user: User,
    name: str,
    description: str = "",
    jira_connection_id,
    source_type: str = "",
    source_id=None,
    note: str = "",
) -> ImportTemplate:
    workspace = require_member(workspace_id=workspace_id, user=user)
    require_editor(user=user, workspace=workspace, action="create_template")
    connection = _get_connection(workspace=workspace, connection_id=jira_connection_id)
    _assert_source(workspace=workspace, source_type=source_type or "", source_id=source_id)
    _assert_unique_name(workspace=workspace, name=name)
    template = ImportTemplate.objects.create(
        workspace=workspace,
        name=name,
        description=description or "",
        jira_connection=connection,
        source_type=source_type or "",
        source_id=source_id,
        created_by=user,
    )
    TemplateVersion.objects.create(
        template=template,
        version_number=1,
        status=TemplateVersionStatus.DRAFT,
        note=note or "",
        created_by=user,
    )
    _audit("import_template.create", template, user, {"version_number": 1})
    logger.info("import_template_created", template_id=str(template.id), workspace_id=str(workspace.id))
    return get_template(workspace_id=workspace.id, template_id=template.id, user=user)


@transaction.atomic
def update_template(
    *,
    template: ImportTemplate,
    user: User,
    name: str | None = None,
    description: str | None = None,
    jira_connection_id=None,
    source_type: str | None = None,
    source_id=None,
    source_fields_set: bool = False,
) -> ImportTemplate:
    require_editor(user=user, workspace=template.workspace, action="update_template")
    from imports.services.locks import hold_lock

    hold_lock(workspace=template.workspace, target_type="template", target_id=template.id, user=user)
    if not template.is_active:
        raise ApiError(
            detail="Deactivated templates cannot be edited.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if name is not None and name != template.name:
        _assert_unique_name(workspace=template.workspace, name=name, exclude_id=template.id)
        template.name = name
    if description is not None:
        template.description = description
    if jira_connection_id is not None and jira_connection_id != template.jira_connection_id:
        if template.published_version_id:
            raise ApiError(
                detail="Jira connection cannot change after a version is published.",
                code="VALIDATION_ERROR",
                field_errors={
                    "jira_connection_id": ["Jira connection cannot change after a version is published."],
                },
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        template.jira_connection = _get_connection(
            workspace=template.workspace,
            connection_id=jira_connection_id,
        )
    if source_fields_set:
        new_type = source_type if source_type is not None else ""
        _assert_source(workspace=template.workspace, source_type=new_type, source_id=source_id)
        template.source_type = new_type
        template.source_id = source_id
    template.save()
    _audit("import_template.update", template, user)
    logger.info("import_template_updated", template_id=str(template.id))
    return get_template(workspace_id=template.workspace_id, template_id=template.id, user=user)


@transaction.atomic
def deactivate_template(*, template: ImportTemplate, user: User) -> ImportTemplate:
    require_editor(user=user, workspace=template.workspace, action="deactivate_template")
    if template.is_active:
        template.is_active = False
        template.save(update_fields=["is_active", "updated_at"])
        _audit("import_template.deactivate", template, user)
        logger.info("import_template_deactivated", template_id=str(template.id))
    return get_template(workspace_id=template.workspace_id, template_id=template.id, user=user)


def list_versions(*, template: ImportTemplate, user: User):
    require_member(workspace_id=template.workspace_id, user=user)
    return list(_version_qs().filter(template=template).order_by("-version_number"))


def get_version(*, template: ImportTemplate, version_id, user: User) -> TemplateVersion:
    require_member(workspace_id=template.workspace_id, user=user)
    try:
        return _version_qs().get(pk=version_id, template=template)
    except TemplateVersion.DoesNotExist as exc:
        raise ApiError(
            detail="Template version not found.",
            code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc


def _open_draft(template: ImportTemplate) -> TemplateVersion | None:
    return template.versions.filter(
        status__in=[TemplateVersionStatus.DRAFT, TemplateVersionStatus.IN_REVIEW],
    ).first()


def _clone_rules(*, source: TemplateVersion, target: TemplateVersion) -> None:
    rules = list(
        TemplateRule.objects.filter(version=source).prefetch_related("mappings").order_by("position"),
    )
    id_map: dict = {}
    for rule in rules:
        cloned = TemplateRule.objects.create(
            version=target,
            name=rule.name,
            position=rule.position,
            issue_type_id=rule.issue_type_id,
            issue_type_name=rule.issue_type_name,
            key_column=rule.key_column,
            parent_column=rule.parent_column,
            row_filter=rule.row_filter or {},
        )
        id_map[rule.id] = cloned
        TemplateFieldMapping.objects.bulk_create(
            [
                TemplateFieldMapping(
                    rule=cloned,
                    position=mapping.position,
                    jira_field_key=mapping.jira_field_key,
                    jira_field_name=mapping.jira_field_name,
                    source_kind=mapping.source_kind,
                    config=mapping.config or {},
                )
                for mapping in rule.mappings.all()
            ],
        )
    for rule in rules:
        if rule.parent_rule_id and rule.parent_rule_id in id_map:
            cloned = id_map[rule.id]
            cloned.parent_rule = id_map[rule.parent_rule_id]
            cloned.save(update_fields=["parent_rule"])


@transaction.atomic
def create_version(
    *,
    template: ImportTemplate,
    user: User,
    note: str = "",
    source_version_id=None,
) -> TemplateVersion:
    require_editor(user=user, workspace=template.workspace, action="create_version")
    if not template.is_active:
        raise ApiError(
            detail="Deactivated templates cannot grow new versions.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if _open_draft(template) is not None:
        raise ApiError(
            detail="A draft version already exists. Publish or keep editing it.",
            code="DRAFT_EXISTS",
            status_code=status.HTTP_409_CONFLICT,
        )
    source = None
    if source_version_id is not None:
        try:
            source = _version_qs().get(pk=source_version_id, template=template)
        except TemplateVersion.DoesNotExist as exc:
            raise ApiError(
                detail="Source version not found on this template.",
                code="VALIDATION_ERROR",
                field_errors={"source_version_id": ["Source version not found on this template."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc
    else:
        source = template.versions.order_by("-version_number").first()
    next_number = (template.versions.aggregate(max_n=Max("version_number"))["max_n"] or 0) + 1
    version = TemplateVersion.objects.create(
        template=template,
        version_number=next_number,
        status=TemplateVersionStatus.DRAFT,
        note=note or "",
        based_on_version_number=source.version_number if source else None,
        created_by=user,
    )
    if source is not None:
        _clone_rules(source=source, target=version)
    _audit(
        "import_template.version.create",
        template,
        user,
        {"version_number": next_number, "based_on_version_number": version.based_on_version_number},
    )
    logger.info(
        "template_version_created",
        template_id=str(template.id),
        version_id=str(version.id),
        version_number=next_number,
    )
    return get_version(template=template, version_id=version.id, user=user)


@transaction.atomic
def update_draft_version(*, version: TemplateVersion, user: User, note: str) -> TemplateVersion:
    template = version.template
    require_editor(user=user, workspace=template.workspace, action="update_version")
    if version.status != TemplateVersionStatus.DRAFT:
        raise ApiError(
            detail="Only draft versions can be edited.",
            code="VERSION_NOT_EDITABLE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    version.note = note
    version.save(update_fields=["note", "updated_at"])
    _audit(
        "import_template.version.update",
        template,
        user,
        {"version_number": version.version_number},
    )
    return get_version(template=template, version_id=version.id, user=user)


@transaction.atomic
def publish_version(*, version: TemplateVersion, user: User, confirm_migration: bool = False) -> TemplateVersion:
    template = version.template
    require_editor(user=user, workspace=template.workspace, action="publish_version")
    if not template.is_active:
        raise ApiError(
            detail="Deactivated templates cannot be published.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if version.status != TemplateVersionStatus.DRAFT:
        raise ApiError(
            detail="Only a draft version can be published.",
            code="VERSION_NOT_EDITABLE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    from tenants.services.membership import user_has_admin_role

    if not user_has_admin_role(user=user, workspace=template.workspace):
        raise ApiError(
            detail="Editors submit a draft for review. An admin approves it.",
            code="PUBLISH_REQUIRES_REVIEW",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    from templates.services.validation import validate_template_version

    report = validate_template_version(version=version)
    if not report["valid"]:
        raise ApiError(
            detail="Template version failed validation.",
            code="TEMPLATE_INVALID",
            field_errors={"rules": [item["message"] for item in report["issues"] if item["severity"] == "error"]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    from templates.services.migration import ensure_migration_confirmed
    from templates.services.review import capture_snapshots

    ensure_migration_confirmed(template=template, confirm=confirm_migration)
    capture_snapshots(version)
    version.status = TemplateVersionStatus.PUBLISHED
    version.published_at = timezone.now()
    version.published_by = user
    version.save(
        update_fields=[
            "status",
            "published_at",
            "published_by",
            "rules_snapshot",
            "settings_snapshot",
            "metadata_snapshot",
            "updated_at",
        ],
    )
    template.published_version = version
    template.save(update_fields=["published_version", "updated_at"])
    _audit(
        "import_template.version.publish",
        template,
        user,
        {"version_number": version.version_number, "version_id": str(version.id)},
    )
    logger.info(
        "template_version_published",
        template_id=str(template.id),
        version_id=str(version.id),
        version_number=version.version_number,
    )
    return get_version(template=template, version_id=version.id, user=user)


@transaction.atomic
def copy_template(
    *,
    template: ImportTemplate,
    user: User,
    name: str,
    jira_connection_id=None,
    description: str | None = None,
) -> ImportTemplate:
    require_editor(user=user, workspace=template.workspace, action="copy_template")
    if not template.is_active:
        raise ApiError(
            detail="Deactivated templates cannot be copied.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    _assert_unique_name(workspace=template.workspace, name=name)
    if jira_connection_id is None:
        connection = template.jira_connection
        if not connection.is_active:
            raise ApiError(
                detail="Jira connection is deactivated.",
                code="VALIDATION_ERROR",
                field_errors={"jira_connection_id": ["Jira connection is deactivated."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    else:
        connection = _get_connection(workspace=template.workspace, connection_id=jira_connection_id)
    source_version = template.published_version or template.versions.order_by("-version_number").first()
    clone = ImportTemplate.objects.create(
        workspace=template.workspace,
        name=name,
        description=template.description if description is None else description,
        jira_connection=connection,
        source_type=template.source_type,
        source_id=template.source_id,
        created_by=user,
    )
    draft = TemplateVersion.objects.create(
        template=clone,
        version_number=1,
        status=TemplateVersionStatus.DRAFT,
        note="",
        based_on_version_number=source_version.version_number if source_version else None,
        created_by=user,
    )
    if source_version is not None:
        _clone_rules(source=source_version, target=draft)
    _audit(
        "import_template.copy",
        clone,
        user,
        {"copied_from": str(template.id)},
    )
    logger.info(
        "import_template_copied",
        source_template_id=str(template.id),
        template_id=str(clone.id),
    )
    return get_template(workspace_id=clone.workspace_id, template_id=clone.id, user=user)
