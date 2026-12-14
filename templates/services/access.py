"""Access control for import templates."""
from accounts.models import User
from core.exceptions import ApiError
from core.logging import get_logger
from rest_framework import status
from tenants.models import Workspace, WorkspaceRole
from tenants.services.membership import get_membership
from tenants.services.workspace import get_workspace

logger = get_logger("templates.access")

EDITOR_ROLES = {WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.EDITOR}


def require_member(*, workspace_id, user: User) -> Workspace:
    return get_workspace(workspace_id=workspace_id, user=user)


def require_editor(*, user: User, workspace: Workspace, action: str) -> None:
    membership = get_membership(user=user, workspace=workspace)
    if membership is None or membership.role not in EDITOR_ROLES:
        logger.warning(
            "template_access_forbidden",
            user_id=str(user.id),
            workspace_id=str(workspace.id),
            action=action,
        )
        raise ApiError(
            detail="You do not have permission to manage import templates.",
            code="FORBIDDEN",
            status_code=status.HTTP_403_FORBIDDEN,
        )
