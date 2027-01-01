from django.core.management.base import BaseCommand

from apps.tracking.service import prune_old_positions


class Command(BaseCommand):
    help = "Delete truck positions recorded more than 30 days ago."

    def handle(self, *args, **options):
        deleted = prune_old_positions()
        self.stdout.write(self.style.SUCCESS(f"deleted {deleted} truck positions"))
