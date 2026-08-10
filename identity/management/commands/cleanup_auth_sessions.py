from django.core.management.base import BaseCommand

from identity.tasks import cleanup_authentication_sessions


class Command(BaseCommand):
    help = "Remove expired or revoked authentication sessions past retention"

    def handle(self, *args, **options):
        count = cleanup_authentication_sessions.run()
        self.stdout.write(self.style.SUCCESS(f"Removed {count} stale authentication sessions"))
