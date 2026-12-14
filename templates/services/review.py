"""Review transitions, comments and version compare for import templates."""
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts.models import User
from audit.services.log_action import log_action
from core.exceptions import ApiError
from templates.models import (
    ReviewDecision,
    TemplateReviewComment,
    TemplateVersion,
    TemplateVersionStatus,
)
from templates.services.access import require_editor, require_member
from tenants.services.membership import user_has_admin_role


def capture_snapshots(version: TemplateVersion) -> None:
    rules = []
    for rule in version.rules.prefetch_related("mappings").select_related("parent_rule").order_by("position"):
        rules.append(
            {
                "name": rule.name,
                "position": rule.position,
                "issue_type_id": rule.issue_type_id,
                "issue_type_name": rule.issue_type_name,
                "parent_rule_name": rule.parent_rule.name if rule.parent_rule_id else None,
                "key_column": rule.key_column,
                "parent_column": rule.parent_column,
                "row_filter": rule.row_filter or {},
                "mappings": [
                    {
                        "jira_field_key": mapping.jira_field_key,
                        "source_kind": mapping.source_kind,
                        "config": mapping.config or {},
                    }
                    for mapping in rule.mappings.all()
                ],
            },
        )
    template = version.template
    version.rules_snapshot = {"rules": rules}
    from templates.services.migration import build_metadata_snapshot

    version.metadata_snapshot = build_metadata_snapshot(template)
    version.settings_snapshot = {
        "template_name": template.name,
        "jira_connection_id": str(template.jira_connection_id),
        "source_type": template.source_type,
        "source_id": str(template.source_id) if template.source_id else None,
    }


def _require_admin(user: User, workspace, action: str) -> None:
    if not user_has_admin_role(user=user, workspace=workspace):
        raise ApiError(
            detail="Admin access required for this review action.",
            code="FORBIDDEN",
            status_code=status.HTTP_403_FORBIDDEN,
        )


@transaction.atomic
def submit_for_review(*, version: TemplateVersion, user: User) -> TemplateVersion:
    template = version.template
    require_editor(user=user, workspace=template.workspace, action="submit_review")
    if version.status != TemplateVersionStatus.DRAFT:
        raise ApiError(
            detail="Only a draft can be submitted for review.",
            code="INVALID_TRANSITION",
            status_code=status.HTTP_400_BAD_REQUEST,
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
    version.status = TemplateVersionStatus.IN_REVIEW
    version.submitted_at = timezone.now()
    version.review_decision = ""
    version.save(update_fields=["status", "submitted_at", "review_decision", "updated_at"])
    log_action(
        action="import_template.review.submit",
        entity_type="template_version",
        entity_id=str(version.id),
        actor=user,
        payload={"template_id": str(template.id), "version_number": version.version_number},
    )
    from templates.services.templates import get_version

    return get_version(template=template, version_id=version.id, user=user)


@transaction.atomic
def decide_review(
    *,
    version: TemplateVersion,
    user: User,
    decision: str,
    comment: str = "",
    confirm_migration: bool = False,
) -> TemplateVersion:
    template = version.template
    _require_admin(user, template.workspace, "decide_review")
    if version.status != TemplateVersionStatus.IN_REVIEW:
        raise ApiError(
            detail="Only a version in review can be approved or rejected.",
            code="INVALID_TRANSITION",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if decision not in {ReviewDecision.APPROVED, ReviewDecision.REJECTED}:
        raise ApiError(
            detail="Decision must be approved or rejected.",
            code="VALIDATION_ERROR",
            field_errors={"decision": ["Use approved or rejected."]},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if comment.strip():
        TemplateReviewComment.objects.create(version=version, author=user, body=comment.strip())
    version.reviewed_at = timezone.now()
    version.reviewed_by = user
    version.review_decision = decision
    if decision == ReviewDecision.REJECTED:
        if not comment.strip():
            raise ApiError(
                detail="A rejection needs a comment.",
                code="VALIDATION_ERROR",
                field_errors={"comment": ["Tell the author what to change."]},
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        version.status = TemplateVersionStatus.DRAFT
        version.save(
            update_fields=["status", "reviewed_at", "reviewed_by", "review_decision", "updated_at"],
        )
    else:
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

        ensure_migration_confirmed(template=template, confirm=confirm_migration)
        capture_snapshots(version)
        version.status = TemplateVersionStatus.PUBLISHED
        version.published_at = timezone.now()
        version.published_by = user
        version.save(
            update_fields=[
                "status",
                "reviewed_at",
                "reviewed_by",
                "review_decision",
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
    log_action(
        action=f"import_template.review.{decision}",
        entity_type="template_version",
        entity_id=str(version.id),
        actor=user,
        payload={"template_id": str(template.id), "version_number": version.version_number},
    )
    from templates.services.templates import get_version

    return get_version(template=template, version_id=version.id, user=user)


@transaction.atomic
def archive_version(*, version: TemplateVersion, user: User) -> TemplateVersion:
    template = version.template
    _require_admin(user, template.workspace, "archive_version")
    if version.status != TemplateVersionStatus.PUBLISHED:
        raise ApiError(
            detail="Only a published version can be archived.",
            code="INVALID_TRANSITION",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    version.status = TemplateVersionStatus.ARCHIVED
    version.save(update_fields=["status", "updated_at"])
    if template.published_version_id == version.id:
        template.published_version = None
        template.save(update_fields=["published_version", "updated_at"])
    log_action(
        action="import_template.version.archive",
        entity_type="template_version",
        entity_id=str(version.id),
        actor=user,
        payload={"template_id": str(template.id)},
    )
    from templates.services.templates import get_version

    return get_version(template=template, version_id=version.id, user=user)


def list_comments(*, version: TemplateVersion, user: User):
    require_member(workspace_id=version.template.workspace_id, user=user)
    return list(version.comments.select_related("author").order_by("created_at"))


@transaction.atomic
def add_comment(*, version: TemplateVersion, user: User, body: str) -> TemplateReviewComment:
    require_editor(user=user, workspace=version.template.workspace, action="comment")
    comment = TemplateReviewComment.objects.create(version=version, author=user, body=body.strip())
    log_action(
        action="import_template.review.comment",
        entity_type="template_version",
        entity_id=str(version.id),
        actor=user,
        payload={"comment_id": str(comment.id)},
    )
    return comment


def _rule_signature(rule: dict) -> dict:
    mappings = {
        item["jira_field_key"]: {"source_kind": item["source_kind"], "config": item["config"]}
        for item in rule.get("mappings") or []
    }
    return {
        "issue_type_id": rule.get("issue_type_id"),
        "parent_rule_name": rule.get("parent_rule_name"),
        "key_column": rule.get("key_column"),
        "parent_column": rule.get("parent_column"),
        "row_filter": rule.get("row_filter") or {},
        "mappings": mappings,
    }


def _live_rules(version: TemplateVersion) -> list[dict]:
    if version.rules_snapshot and version.rules_snapshot.get("rules"):
        return version.rules_snapshot["rules"]
    capture_snapshots(version)
    return version.rules_snapshot.get("rules") or []


def compare_versions(*, template, left_id, right_id, user: User) -> dict:
    from templates.services.templates import get_version

    left = get_version(template=template, version_id=left_id, user=user)
    right = get_version(template=template, version_id=right_id, user=user)
    left_rules = {rule["name"]: rule for rule in _live_rules(left)}
    right_rules = {rule["name"]: rule for rule in _live_rules(right)}
    added = sorted(set(right_rules) - set(left_rules))
    removed = sorted(set(left_rules) - set(right_rules))
    changed = []
    for name in sorted(set(left_rules) & set(right_rules)):
        before = _rule_signature(left_rules[name])
        after = _rule_signature(right_rules[name])
        fields = []
        for key in ("issue_type_id", "parent_rule_name", "key_column", "parent_column", "row_filter"):
            if before[key] != after[key]:
                fields.append(key)
        before_maps = before["mappings"]
        after_maps = after["mappings"]
        for field_key in sorted(set(before_maps) | set(after_maps)):
            if before_maps.get(field_key) != after_maps.get(field_key):
                fields.append(f"mappings.{field_key}")
        if fields:
            changed.append({"name": name, "fields": fields})
    return {
        "left_version_id": str(left.id),
        "right_version_id": str(right.id),
        "left_version_number": left.version_number,
        "right_version_number": right.version_number,
        "added_rules": added,
        "removed_rules": removed,
        "changed_rules": changed,
    }
