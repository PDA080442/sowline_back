"""The demo command can be run twice without duplicating the workspace."""
import pytest
from django.core.management import call_command

from accounts.models import User
from imports.models import ImportJob
from tenants.models import Workspace

pytestmark = pytest.mark.django_db


def test_seed_demo_is_idempotent():
    call_command("seed_demo")
    call_command("seed_demo")

    assert User.objects.filter(email="demo@sowline.local", is_active=True).count() == 1
    assert Workspace.objects.filter(name="Sowline Demo").count() == 1
    user = User.objects.get(email="demo@sowline.local")
    assert user.check_password("sowline-demo")
    jobs = ImportJob.objects.filter(workspace__name="Sowline Demo")
    assert jobs.count() == 1
    assert jobs.get().summary["rows"] == 1
