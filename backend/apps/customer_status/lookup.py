"""What a customer may be told about one load: "where is my load?".

Every fact here is worked out by code from the carrier's own records. A customer
quotes a tracking code; there is no look-up by load number, because load numbers
can be guessed. The code is an HMAC of the carrier and load ids, so nothing new is
stored. Changing DJANGO_SECRET_KEY changes every code.

Left out on purpose: driver details, truck ids, pay rates, exact coordinates, and
any position once the load is no longer the one on the road.
"""

import base64
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.assignments.models import Assignment
from apps.fleet.models import Carrier
from apps.tracking.models import TruckPosition
from apps.tracking.service import FRESH_SECONDS
from integrations.distance import haversine_miles

MIN_TOKEN = 16
TAG_LENGTH = 10  # base32 characters, 50 bits

# An offer the carrier has not accepted is not yet the customer's shipment.
VISIBLE = (Assignment.Status.ACCEPTED, Assignment.Status.DISPATCHED, Assignment.Status.DELIVERED)

STATUS_TEXT = {
    Assignment.Status.ACCEPTED: "booked; the truck is not dispatched yet",
    Assignment.Status.DISPATCHED: "dispatched; the truck is working on this load",
    Assignment.Status.DELIVERED: "delivered",
}


def carrier_username() -> str:
    """The one carrier whose loads may be looked up, or "" while the server is off."""
    if len(settings.HAULRANK_MCP_TOKEN) < MIN_TOKEN:
        return ""
    return settings.HAULRANK_MCP_CARRIER


def tracking_code(carrier_id: int, load_id: int) -> str:
    digest = salted_hmac(
        "haulrank.tracking-code", f"{carrier_id}:{load_id}", algorithm="sha256"
    ).digest()
    return f"HR-{load_id}-{base64.b32encode(digest).decode()[:TAG_LENGTH]}"


def _load_id(code: str, carrier_id: int) -> int | None:
    parts = code.strip().upper().split("-")
    if len(parts) != 3 or not (parts[1].isascii() and parts[1].isdigit()) or len(parts[1]) > 12:
        return None
    load_id = int(parts[1])
    expected = tracking_code(carrier_id, load_id)
    return load_id if constant_time_compare(code.strip().upper(), expected) else None


def load_status(code: str) -> dict | None:
    """Facts for one load, or None. Every kind of "no" looks the same to the caller."""
    username = carrier_username()
    carrier = Carrier.objects.filter(owner__username=username).first() if username else None
    if carrier is None:
        return None
    load_id = _load_id(code, carrier.id)
    if load_id is None:
        return None
    assignment = (
        Assignment.objects.filter(load_id=load_id, truck__carrier=carrier, status__in=VISIBLE)
        .select_related("load")
        .order_by("-id")
        .first()
    )
    if assignment is None:
        return None

    now = timezone.now()
    load = assignment.load
    planned_by = load.pickup_window_end + timedelta(hours=load.est_transit_hours)
    status = assignment.status
    position, note, fix = None, None, None
    if status == Assignment.Status.DISPATCHED:
        fix, note = _fix_for(assignment)
    if fix:
        miles = haversine_miles(fix.latitude, fix.longitude, load.dest_lat, load.dest_lon)
        position = {
            "approx_latitude": round(fix.latitude, 1),
            "approx_longitude": round(fix.longitude, 1),
            "approx_miles_to_delivery_straight_line": 5 * round(miles / 5),
            "recorded_at": _iso(fix.recorded_at),
            "age_minutes": max(int((now - fix.recorded_at).total_seconds() // 60), 0),
            "simulated": fix.simulated,
        }
    late, how = _lateness(assignment, planned_by, fix, now)

    facts = {
        "status": status,
        "status_meaning": STATUS_TEXT[status],
        "delivery_area": load.dest_market,
        "planned_pickup_from": _iso(load.pickup_window_start),
        "planned_pickup_until": _iso(load.pickup_window_end),
        "planned_delivery_by": _iso(planned_by),
        "planned_delivery_basis": "end of the pickup window plus estimated driving hours, without rest stops",
        "last_known_position": position,
        "looks_late": late,
        "how_late_was_worked_out": how,
        "checked_at": _iso(now),
    }
    if note:
        facts["position_note"] = note
    if status == Assignment.Status.DELIVERED:
        facts["marked_delivered_at"] = _iso(_changed_to(assignment, status))
    if username == settings.DEMO_USERNAME:
        facts["demo_data"] = "This is a demo: the load, its times and any position are made up."
    return facts


def _fix_for(assignment: Assignment):
    """The newest position that belongs to this load, and why there is none."""
    others = Assignment.objects.filter(
        truck_id=assignment.truck_id, status=Assignment.Status.DISPATCHED
    ).exclude(pk=assignment.pk)
    if others.exists():
        return None, "Position withheld: the truck is recorded on more than one load."
    dispatched_at = _changed_to(assignment, Assignment.Status.DISPATCHED)
    positions = TruckPosition.objects.filter(truck_id=assignment.truck_id)
    if dispatched_at:
        # Earlier fixes show where the truck was on somebody else's job.
        positions = positions.filter(recorded_at__gte=dispatched_at)
    fix = positions.order_by("-recorded_at", "-id").first()
    return fix, None if fix else "No position has arrived since dispatch."


def _lateness(assignment, planned_by, fix, now) -> tuple[str, str]:
    """("yes" | "no" | "unknown", the rule that decided it)."""
    status = assignment.status
    if status == Assignment.Status.DELIVERED:
        done = _changed_to(assignment, status)
        if done is None:
            return "unknown", "No delivery time is recorded."
        rule = "Compares the time it was marked delivered with the planned delivery time."
        return ("yes" if done > planned_by else "no"), rule
    if status == Assignment.Status.ACCEPTED:
        if now > assignment.load.pickup_window_end:
            return "yes", "The pickup window has closed and no dispatch is recorded."
        return "no", "The pickup window has not closed yet."
    if now > planned_by:
        return "yes", "The planned delivery time has passed and it is not marked delivered."
    if fix is None:
        return "unknown", "The planned time has not passed, but there is no position to estimate from."
    miles = haversine_miles(
        fix.latitude, fix.longitude, assignment.load.dest_lat, assignment.load.dest_lon
    )
    arrival = fix.recorded_at + timedelta(hours=miles / settings.AVG_SPEED_MPH)
    basis = (
        f"Straight-line distance from the last position at {settings.AVG_SPEED_MPH:.0f} mph; "
        "roads and rest stops make the real arrival later."
    )
    if arrival > planned_by:
        return "yes", f"Even this optimistic estimate is after the planned time. {basis}"
    if (now - fix.recorded_at).total_seconds() > FRESH_SECONDS:
        return "unknown", "The last position is too old to say it is on time."
    return "no", f"The estimate is within the planned time. {basis}"


def _changed_to(assignment: Assignment, status: str) -> datetime | None:
    for entry in reversed(assignment.status_history or []):
        if entry.get("status") == status:
            return datetime.fromisoformat(entry["at"])
    return None


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat(timespec="minutes") if moment else None
