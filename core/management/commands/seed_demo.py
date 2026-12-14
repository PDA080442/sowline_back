"""Load a local demo workspace. The Jira token is a placeholder and is never a real credential."""
import uuid

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import Profile, User
from imports.models import ImportJob, ImportJobKind, ImportJobStage, ImportJobStatus
from jira.models import JiraConnection, JiraField, JiraIssueType, JiraProjectMetadata, JiraSyncStatus, JiraTestStatus
from jira.services.crypto import encrypt_secret
from sources.models import PresetSourceType, SourceSnapshot
from templates.models import (
    ImportTemplate,
    MappingSourceKind,
    TemplateFieldMapping,
    TemplateRule,
    TemplateVersion,
    TemplateVersionStatus,
)
from tenants.models import Workspace
from tenants.services.workspace import create_workspace

DEMO_EMAIL = "demo@sowline.local"
DEMO_PASSWORD = "sowline-demo"
DEMO_WORKSPACE = "Sowline Demo"
DEMO_TOKEN = "demo-not-a-real-token"


class Command(BaseCommand):
    help = "Create the local demo user, workspace, template, and a finished dry-run."

    def handle(self, *args, **options):
        user = _user()
        workspace = _workspace(user)
        connection = _connection(workspace, user)
        template, version = _template(workspace, connection, user)
        _job(workspace, template, version, user)
        self.stdout.write(f"Demo ready for {DEMO_EMAIL} in workspace {workspace.slug}")


def _user() -> User:
    user, _created = User.objects.get_or_create(
        email=DEMO_EMAIL,
        defaults={"is_active": True},
    )
    user.is_active = True
    user.set_password(DEMO_PASSWORD)
    user.save()
    Profile.objects.get_or_create(user=user)
    return user


def _workspace(user: User) -> Workspace:
    existing = Workspace.objects.filter(owner=user, name=DEMO_WORKSPACE).first()
    if existing is not None:
        return existing
    return create_workspace(user=user, name=DEMO_WORKSPACE)


def _connection(workspace: Workspace, user: User) -> JiraConnection:
    connection = JiraConnection.objects.filter(workspace=workspace, name="Demo Jira").first()
    if connection is None:
        connection = JiraConnection.objects.create(
            workspace=workspace,
            name="Demo Jira",
            base_url="https://demo.atlassian.net",
            email=DEMO_EMAIL,
            api_token_encrypted=encrypt_secret(DEMO_TOKEN),
            project_key="DEMO",
            created_by=user,
            last_test_status=JiraTestStatus.UNKNOWN,
        )
    metadata, _created = JiraProjectMetadata.objects.get_or_create(
        connection=connection,
        defaults={
            "project_id": "10000",
            "project_name": "Demo",
            "project_key": "DEMO",
            "status": JiraSyncStatus.FRESH,
            "fetched_at": timezone.now(),
        },
    )
    JiraIssueType.objects.get_or_create(
        metadata=metadata,
        jira_id="10001",
        defaults={"name": "Story", "hierarchy_level": 0, "is_subtask": False},
    )
    JiraField.objects.get_or_create(
        metadata=metadata,
        key="summary",
        defaults={"jira_id": "summary", "name": "Summary", "is_required": True, "template_field_type": "text"},
    )
    return connection


def _template(workspace, connection, user):
    template = ImportTemplate.objects.filter(workspace=workspace, name="Sprint backlog", is_active=True).first()
    if template is None:
        source_id = uuid.uuid4()
        template = ImportTemplate.objects.create(
            workspace=workspace,
            name="Sprint backlog",
            description="Demo mapping from a spreadsheet column onto Jira Story summary.",
            jira_connection=connection,
            source_type=PresetSourceType.FILE,
            source_id=source_id,
            created_by=user,
        )
    version = template.versions.filter(version_number=1).first()
    if version is None:
        version = TemplateVersion.objects.create(
            template=template,
            version_number=1,
            status=TemplateVersionStatus.PUBLISHED,
            note="Demo version",
            created_by=user,
            published_by=user,
            published_at=timezone.now(),
        )
        template.published_version = version
        template.save(update_fields=["published_version", "updated_at"])
    if not version.rules.exists():
        rule = TemplateRule.objects.create(
            version=version,
            name="Story",
            position=0,
            issue_type_id="10001",
            issue_type_name="Story",
            key_column="Key",
            row_filter={"column": "Type", "equals": "Story"},
        )
        TemplateFieldMapping.objects.create(
            rule=rule,
            position=0,
            jira_field_key="summary",
            jira_field_name="Summary",
            source_kind=MappingSourceKind.COLUMN,
            config={"column": "Summary"},
        )
    return template, version


def _job(workspace, template, version, user):
    if ImportJob.objects.filter(workspace=workspace, template=template, kind=ImportJobKind.DRY_RUN).exists():
        return
    snapshot = SourceSnapshot.objects.create(
        workspace=workspace,
        source_type=PresetSourceType.FILE,
        source_id=template.source_id or uuid.uuid4(),
        is_active=True,
        row_count=1,
        sheet_count=1,
        data={
            "sheets": [
                {
                    "name": "Backlog",
                    "columns": [{"name": "Type"}, {"name": "Summary"}],
                    "rows": [["Story", "Fix login"]],
                }
            ]
        },
        created_by=user,
    )
    now = timezone.now()
    ImportJob.objects.create(
        workspace=workspace,
        template=template,
        template_version=version,
        snapshot=snapshot,
        kind=ImportJobKind.DRY_RUN,
        status=ImportJobStatus.SUCCEEDED,
        stage=ImportJobStage.DONE,
        triggered_by=user,
        summary={"rows": 1, "matched_rows": 1, "plan_items": 1, "errors": 0, "warnings": 0},
        started_at=now,
        finished_at=now,
    )
