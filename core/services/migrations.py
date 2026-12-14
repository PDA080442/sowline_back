"""Release checks for backward-compatible, reversible migrations."""
from django.apps import apps
from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader


def project_labels() -> set[str]:
    labels = set()
    for entry in settings.LOCAL_APPS:
        prefix = entry.split(".apps.")[0]
        for candidate in apps.get_app_configs():
            if candidate.name == prefix:
                labels.add(candidate.label)
    return labels


def irreversible_migrations() -> list[str]:
    loader = MigrationLoader(connection, ignore_no_migrations=True)
    labels = project_labels()
    found = []
    for (app_label, name), migration in sorted(loader.disk_migrations.items()):
        if app_label not in labels:
            continue
        for operation in migration.operations:
            reversible = getattr(operation, "reversible", True)
            ok = reversible() if callable(reversible) else bool(reversible)
            if not ok:
                found.append(f"{app_label}.{name}: {operation.__class__.__name__}")
    return found


def rollback_plan() -> list[str]:
    """Shell commands that unapply each project app's latest migration."""
    executor = MigrationExecutor(connection)
    labels = project_labels()
    commands = []
    for app_label, name in sorted(executor.loader.graph.leaf_nodes()):
        if app_label not in labels:
            continue
        parents = list(executor.loader.graph.node_map[(app_label, name)].parents)
        if parents:
            _parent_app, parent_name = sorted(parents)[0]
            target = parent_name
        else:
            target = "zero"
        commands.append(f"python manage.py migrate {app_label} {target}")
    return commands
