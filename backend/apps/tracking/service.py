"""Position ingest, newest-position lookup, ETA and retention.

Rules in one place:
- A position is stored only for a truck the caller owns.
- It is stored only while that truck has an accepted or dispatched assignment.
- recorded_at may not be more than a minute ahead of the server clock.
- Resends are ignored through the unique (truck, recorded_at) constraint.
- "Newest" means the latest recorded_at, so a late old fix never replaces it.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from apps.assignments.models import Assignment
from apps.fleet.models import Truck
from integrations.distance import haversine_miles

from .models import TruckPosition

TRACKING_STATUSES = (Assignment.Status.ACCEPTED, Assignment.Status.DISPATCHED)
FRESH_SECONDS = 5 * 60  # older fixes are shown as "last seen"
CLOCK_SKEW = timedelta(minutes=1)
ARRIVAL_RADIUS_MI = 5.0
RETENTION = timedelta(days=30)


def ingest(user, items: list[dict]) -> dict:
    owned = set(Truck.objects.filter(carrier__owner=user).values_list("id", flat=True))
    wanted = {i["truck"] for i in items if i["truck"] in owned}
    active = set(
        Assignment.objects.filter(truck_id__in=wanted, status__in=TRACKING_STATUSES)
        .values_list("truck_id", flat=True)
    )
    now = timezone.now()
    rows, rejected = [], []
    for index, item in enumerate(items):
        reason = None
        if item["truck"] not in owned:
            reason = "truck not found"  # same text for "not yours" so ids do not leak
        elif item["recorded_at"] > now + CLOCK_SKEW:
            reason = "recorded_at is in the future"
        elif item["truck"] not in active:
            reason = "truck has no accepted or dispatched assignment"
        if reason:
            rejected.append({"index": index, "truck": item["truck"], "reason": reason})
            continue
        rows.append(
            TruckPosition(
                truck_id=item["truck"],
                latitude=item["latitude"],
                longitude=item["longitude"],
                recorded_at=item["recorded_at"],
            )
        )
    # ignore_conflicts: a phone that resends the same fix gets no error.
    TruckPosition.objects.bulk_create(rows, ignore_conflicts=True)
    return {"received": len(rows), "rejected": rejected}


def simulate_fix(
    assignment: Assignment, progress: float, recorded_at=None, start=None
) -> TruckPosition:
    """A demo position on the straight line to the destination, flagged simulated."""
    truck, load = assignment.truck, assignment.load
    lat, lon = start or (truck.current_lat, truck.current_lon)
    return TruckPosition(
        truck=truck,
        latitude=lat + (load.dest_lat - lat) * progress,
        longitude=lon + (load.dest_lon - lon) * progress,
        recorded_at=recorded_at or timezone.now(),
        simulated=True,
    )


def latest_for_user(user) -> list[dict]:
    now = timezone.now()
    newest = TruckPosition.objects.filter(truck_id=OuterRef("pk")).order_by(
        "-recorded_at", "-id"
    )
    trucks = list(
        Truck.objects.filter(carrier__owner=user)
        .annotate(latest_position_id=Subquery(newest.values("id")[:1]))
        .order_by("id")
    )
    positions = TruckPosition.objects.in_bulk(
        [t.latest_position_id for t in trucks if t.latest_position_id]
    )
    assignments = {}
    for a in (
        Assignment.objects.filter(
            truck__in=trucks, status__in=TRACKING_STATUSES
        )
        .select_related("load")
        .order_by("id")
    ):
        assignments[a.truck_id] = a  # newest wins if a truck somehow has two

    out = []
    for truck in trucks:
        pos = positions.get(truck.latest_position_id)
        a = assignments.get(truck.id)
        out.append(
            {
                "truck": truck.id,
                "position": _position_dict(pos, now) if pos else None,
                "assignment": _assignment_dict(a, pos, now) if a else None,
            }
        )
    return out


def _position_dict(pos: TruckPosition, now) -> dict:
    age = int((now - pos.recorded_at).total_seconds())
    return {
        "latitude": pos.latitude,
        "longitude": pos.longitude,
        "recorded_at": pos.recorded_at.isoformat(),
        "received_at": pos.received_at.isoformat(),
        "simulated": pos.simulated,
        "age_seconds": max(age, 0),
    }


def _assignment_dict(a: Assignment, pos: TruckPosition | None, now) -> dict:
    data = {"id": a.id, "status": a.status, "dest_lat": a.load.dest_lat, "dest_lon": a.load.dest_lon}
    if pos is None:
        return {**data, "distance_to_dest_mi": None, "eta": None, "suggest_delivered": False}
    miles = haversine_miles(pos.latitude, pos.longitude, a.load.dest_lat, a.load.dest_lon)
    hours = miles / settings.AVG_SPEED_MPH
    fresh = (now - pos.recorded_at).total_seconds() <= FRESH_SECONDS
    return {
        **data,
        "distance_to_dest_mi": round(miles, 1),
        # Straight line at the average speed: a rough estimate, not routing.
        "eta": (now + timedelta(hours=hours)).isoformat(),
        # Only a person confirms delivery; this just draws their attention.
        "suggest_delivered": bool(
            fresh and a.status == Assignment.Status.DISPATCHED and miles <= ARRIVAL_RADIUS_MI
        ),
    }


def prune_old_positions(now=None) -> int:
    cutoff = (now or timezone.now()) - RETENTION
    deleted, _ = TruckPosition.objects.filter(recorded_at__lt=cutoff).delete()
    return deleted
