"""Project migrations stay reversible, and one app can be unapplied and reapplied."""
import pytest
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from core.services.migrations import irreversible_migrations, rollback_plan

pytestmark = pytest.mark.django_db(transaction=True)


def test_project_migrations_are_reversible():
    assert irreversible_migrations() == []
    plan = rollback_plan()
    assert any(line.startswith("python manage.py migrate notifications ") for line in plan)


def test_check_migrations_command():
    call_command("check_migrations")


def _applied(app_label):
    executor = MigrationExecutor(connection)
    return {node for node in executor.loader.applied_migrations if node[0] == app_label}


def test_notifications_migration_roundtrip():
    try:
        call_command("migrate", "notifications", "zero", verbosity=0, interactive=False)
        assert _applied("notifications") == set()
        call_command("migrate", "notifications", verbosity=0, interactive=False)
        assert _applied("notifications")
    finally:
        if not _applied("notifications"):
            call_command("migrate", "notifications", verbosity=0, interactive=False)
