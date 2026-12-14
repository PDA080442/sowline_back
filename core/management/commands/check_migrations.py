"""Fail the release when a project migration cannot be reversed."""
from django.core.management.base import BaseCommand, CommandError

from core.services.migrations import irreversible_migrations, rollback_plan


class Command(BaseCommand):
    help = "Verify project migrations are reversible and print the rollback commands."

    def handle(self, *args, **options):
        blocked = irreversible_migrations()
        if blocked:
            for item in blocked:
                self.stderr.write(item)
            raise CommandError("Project migrations must be reversible before a release.")
        self.stdout.write("Project migrations are reversible.")
        for command in rollback_plan():
            self.stdout.write(command)
