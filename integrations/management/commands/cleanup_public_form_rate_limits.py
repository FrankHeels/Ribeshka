"""Remove one bounded batch of expired public-form rate-limit buckets."""

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from integrations.public_forms import cleanup_public_form_rate_limits


class Command(BaseCommand):
    help = "Delete up to 1000 expired public-form rate-limit buckets."

    def handle(self, *args, **options):
        try:
            count = cleanup_public_form_rate_limits()
        except DatabaseError:
            raise CommandError("public_form_rate_cleanup_database_unavailable") from None
        self.stdout.write(f"public_form_rate_limits_removed count={count}")
