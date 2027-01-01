"""Demo only: write simulated fixes for trucks with a live assignment.

Walks each truck in a straight line from its last known spot to the load's
destination, one fix every --interval seconds, ending at the destination.
Fixes are flagged simulated=True and the UI labels them.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.assignments.models import Assignment
from apps.tracking.models import TruckPosition
from apps.tracking.service import TRACKING_STATUSES

User = get_user_model()


class Command(BaseCommand):
    help = "Write simulated truck positions for the demo user. Run by hand only."

    def add_arguments(self, parser):
        parser.add_argument("--username", default="demo")
        parser.add_argument("--steps", type=int, default=20)
        parser.add_argument("--interval", type=int, default=15, help="seconds between fixes")
        parser.add_argument(
            "--force", action="store_true", help="allow with DEBUG off (never in production)"
        )

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("Refusing to simulate with DEBUG off. Use --force on a demo database only.")
        if opts["steps"] < 1 or opts["interval"] < 1:
            raise CommandError("--steps and --interval must be at least 1")
        user = User.objects.filter(username=opts["username"]).first()
        if user is None:
            raise CommandError(f"No user {opts['username']!r}. Run seed_demo first.")

        assignments = (
            Assignment.objects.filter(
                truck__carrier__owner=user, status__in=TRACKING_STATUSES
            )
            .select_related("truck", "load")
            .order_by("id")
        )
        now = timezone.now()
        written = 0
        for a in assignments:
            truck, load = a.truck, a.load
            n = opts["steps"]
            rows = []
            for i in range(1, n + 1):
                f = i / n  # the last fix is exactly at the destination
                rows.append(
                    TruckPosition(
                        truck=truck,
                        latitude=truck.current_lat + (load.dest_lat - truck.current_lat) * f,
                        longitude=truck.current_lon + (load.dest_lon - truck.current_lon) * f,
                        recorded_at=now - timedelta(seconds=(n - i) * opts["interval"]),
                        simulated=True,
                    )
                )
            TruckPosition.objects.bulk_create(rows, ignore_conflicts=True)
            written += len(rows)
            self.stdout.write(f"truck#{truck.id} → load#{load.id}: {len(rows)} simulated fixes")
        self.stdout.write(self.style.SUCCESS(f"wrote {written} simulated positions"))
