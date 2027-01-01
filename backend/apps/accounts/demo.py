"""Keep the public demo usable. Visitors share one account, so their offers would use up the sample loads."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.assignments.models import Assignment
from apps.tracking.models import TruckPosition

IDLE = timedelta(minutes=30)


def _last_change(assignment: Assignment) -> datetime:
    return datetime.fromisoformat(assignment.status_history[-1]["at"])


def reset_if_idle() -> bool:
    """Clear the demo account's offers and simulated drives, unless someone used them in the last 30 minutes."""
    used_since = timezone.now() - IDLE
    own = {"truck__carrier__owner__username": settings.DEMO_USERNAME}
    with transaction.atomic():
        # Locks seeded on purpose (seed_demo --brownfield) stay.
        rows = [
            a for a in Assignment.objects.select_for_update(of=("self",)).filter(**own)
            if a.status_history[0].get("by") != "seed_brownfield"
        ]
        if not rows or max(map(_last_change, rows)) > used_since:
            return False
        if TruckPosition.objects.filter(**own, received_at__gt=used_since).exists():
            return False
        TruckPosition.objects.filter(truck_id__in={a.truck_id for a in rows}, simulated=True).delete()
        Assignment.objects.filter(pk__in=[a.pk for a in rows]).delete()
    return True
