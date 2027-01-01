"""Database prefilter for ranking.

The engine only scores loads that are equipment-matched, HOS-feasible and, for
return legs, within the backhaul radius. The SQL here is a superset of that
(bounding boxes plus equipment), so the exact checks stay in Python. Taken
loads are dropped in SQL: they can never be assigned again.
"""

from __future__ import annotations

from django.db.models import Q

from apps.assignments.models import Assignment
from apps.backhaul.engine import RETURN_RADIUS_MILES
from apps.loads.models import Load
from apps.scoring.engine import AVG_SPEED_MPH, LoadInput, TruckInput
from integrations.distance import bbox_for_radius

TAKEN_STATUSES = (
    Assignment.Status.ACCEPTED,
    Assignment.Status.DISPATCHED,
    Assignment.Status.DELIVERED,
)


def to_load_input(load: Load) -> LoadInput:
    return LoadInput(
        id=load.id,
        origin_lat=load.origin_lat,
        origin_lon=load.origin_lon,
        dest_lat=load.dest_lat,
        dest_lon=load.dest_lon,
        dest_market=load.dest_market,
        miles=load.miles,
        rate_usd=load.rate_usd,
        equipment_type=load.equipment_type,
        est_transit_hours=load.est_transit_hours,
    )


def _origin_box_q(lat: float, lon: float, radius_miles: float) -> Q:
    q = Q()
    for lat_lo, lat_hi, lon_lo, lon_hi in bbox_for_radius(lat, lon, radius_miles):
        q |= Q(
            origin_lat__gte=lat_lo,
            origin_lat__lte=lat_hi,
            origin_lon__gte=lon_lo,
            origin_lon__lte=lon_hi,
        )
    return q


def _open_loads(equipment_type: str):
    taken = Assignment.objects.filter(status__in=TAKEN_STATUSES).values("load_id")
    return Load.objects.filter(equipment_type=equipment_type).exclude(pk__in=taken)


def truck_candidates_qs(truck: TruckInput):
    """Open loads whose origin is within the HOS-implied reach of the truck.

    The engine requires deadhead_hours + transit <= hos, and transit >= 0, so
    deadhead <= hos * AVG_SPEED_MPH. Anything beyond that radius is never feasible.
    """
    radius = max(truck.hos_hours_remaining, 0.0) * AVG_SPEED_MPH
    return _open_loads(truck.equipment_type).filter(_origin_box_q(truck.lat, truck.lon, radius))


def truck_candidates(truck: TruckInput) -> list[LoadInput]:
    return [to_load_input(l) for l in truck_candidates_qs(truck).order_by("id")]


def fleet_candidates(trucks: list[TruckInput], keep_ids: list[int]) -> list[LoadInput]:
    """Loads a fleet plan may use: open ones some truck could reach, plus keep_ids
    (this carrier's own committed loads, which the solver holds in place)."""
    ids = set(keep_ids)
    for truck in trucks:
        ids.update(truck_candidates_qs(truck).values_list("id", flat=True))
    return [to_load_input(l) for l in Load.objects.filter(pk__in=ids).order_by("id")]


def return_candidates(outbounds: list[LoadInput], equipment_type: str) -> list[LoadInput]:
    """Open return loads starting within the backhaul radius of any outbound drop-off."""
    if not outbounds:
        return []
    q = Q()
    for o in outbounds:
        q |= _origin_box_q(o.dest_lat, o.dest_lon, RETURN_RADIUS_MILES)
    qs = _open_loads(equipment_type).filter(q)
    return [to_load_input(l) for l in qs.order_by("id")]
