"""Pure scoring engine — no ORM, no LLM."""

from __future__ import annotations

from dataclasses import dataclass
from math import inf

from integrations.distance import haversine_miles

WEIGHTS = {
    "rate": 0.30,
    "deadhead": 0.25,
    "fuel": 0.20,
    "hos": 0.15,
    "market": 0.10,
}
AVG_SPEED_MPH = 55.0
# Bump when the scoring math changes so cached rank results are not reused.
ENGINE_VERSION = "3"


@dataclass(frozen=True)
class TruckInput:
    id: int
    equipment_type: str
    lat: float
    lon: float
    mpg: float
    hos_hours_remaining: float
    preferred_markets: list[str]
    no_go_markets: list[str]


@dataclass(frozen=True)
class LoadInput:
    id: int
    origin_lat: float
    origin_lon: float
    dest_lat: float
    dest_lon: float
    dest_market: str
    miles: float
    rate_usd: float
    equipment_type: str
    est_transit_hours: float


@dataclass(frozen=True)
class ScoreResult:
    load_id: int
    rate_per_mile_score: float
    deadhead_penalty: float
    fuel_efficiency_score: float
    hos_feasibility: float
    market_preference_score: float
    overall: float
    deadhead_miles: float
    rate_per_mile: float


def _minmax(values: list[float]) -> list[float]:
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi == lo:
        return [1.0] * len(values)
    return [(v - lo) / (hi - lo) for v in values]


def net_per_paid_mile(
    rate_per_mile: float,
    fuel_cost_per_mi: float,
    deadhead_mi: float,
    loaded_mi: float,
) -> float:
    """Rate per paid mile minus fuel for every mile driven.

    Fuel for the empty miles to pickup is spread over the paid miles:
    fuel_cost_per_mi * (1 + deadhead_mi / loaded_mi). If loaded_mi is zero or
    missing there is nothing to spread over, so only the loaded-mile fuel is
    charged (is_feasible already excludes such loads from ranking).
    """
    if not loaded_mi or loaded_mi <= 0:
        return rate_per_mile - fuel_cost_per_mi
    return rate_per_mile - fuel_cost_per_mi * (1.0 + deadhead_mi / loaded_mi)


def _market_raw(load: LoadInput, truck: TruckInput) -> float:
    if load.dest_market in truck.no_go_markets:
        return 0.0
    if load.dest_market in truck.preferred_markets:
        return 1.0
    return 0.5


def is_feasible(
    truck: TruckInput,
    load: LoadInput,
    avg_speed_mph: float = AVG_SPEED_MPH,
) -> bool:
    """True if equipment matches and HOS covers deadhead + transit (equality allowed)."""
    if load.miles <= 0 or load.rate_usd < 0:
        return False
    if load.equipment_type != truck.equipment_type:
        return False
    deadhead = haversine_miles(truck.lat, truck.lon, load.origin_lat, load.origin_lon)
    deadhead_hours = deadhead / avg_speed_mph if avg_speed_mph > 0 else inf
    # Product rule: exclude only when required hours *exceed* remaining (`>`).
    return deadhead_hours + load.est_transit_hours <= truck.hos_hours_remaining


@dataclass(frozen=True)
class _Measure:
    """Raw numbers for one feasible (truck, load) pair, before scaling."""

    load_id: int
    rpm: float
    deadhead: float
    net_per_mi: float
    market: float


def _measure(
    truck: TruckInput,
    loads: list[LoadInput],
    diesel_usd_per_gal: float,
    avg_speed_mph: float,
) -> list[_Measure]:
    """HOS-infeasible and wrong-equipment loads are left out."""
    fuel_cost_per_mi = diesel_usd_per_gal / truck.mpg if truck.mpg > 0 else 0.0
    out = []
    for load in loads:
        if not is_feasible(truck, load, avg_speed_mph):
            continue
        deadhead = haversine_miles(truck.lat, truck.lon, load.origin_lat, load.origin_lon)
        rpm = load.rate_usd / load.miles
        net_per_mi = net_per_paid_mile(rpm, fuel_cost_per_mi, deadhead, load.miles)
        out.append(_Measure(load.id, rpm, deadhead, net_per_mi, _market_raw(load, truck)))
    return out


def _score(candidates: list[_Measure]) -> list[ScoreResult]:
    """Scale each factor to 0..1 across the given pairs and weigh them. Keeps input order."""
    if not candidates:
        return []

    rpm_n = _minmax([c.rpm for c in candidates])
    # less deadhead is better → invert after normalize
    dh_n = _minmax([c.deadhead for c in candidates])
    dh_inv = [1.0 - x for x in dh_n]
    fuel_n = _minmax([c.net_per_mi for c in candidates])
    market_n = _minmax([c.market for c in candidates])
    # HOS already filtered; surviving loads get 1.0
    hos = 1.0

    results: list[ScoreResult] = []
    for i, c in enumerate(candidates):
        overall = (
            WEIGHTS["rate"] * rpm_n[i]
            + WEIGHTS["deadhead"] * dh_inv[i]
            + WEIGHTS["fuel"] * fuel_n[i]
            + WEIGHTS["hos"] * hos
            + WEIGHTS["market"] * market_n[i]
        )
        results.append(
            ScoreResult(
                load_id=c.load_id,
                rate_per_mile_score=rpm_n[i],
                deadhead_penalty=dh_n[i],
                fuel_efficiency_score=fuel_n[i],
                hos_feasibility=hos,
                market_preference_score=market_n[i],
                overall=overall,
                deadhead_miles=c.deadhead,
                rate_per_mile=c.rpm,
            )
        )
    return results


def rank_loads(
    truck: TruckInput,
    loads: list[LoadInput],
    diesel_usd_per_gal: float,
    avg_speed_mph: float = AVG_SPEED_MPH,
) -> list[ScoreResult]:
    """Rank feasible, equipment-matching loads for one truck, best first."""
    results = _score(_measure(truck, loads, diesel_usd_per_gal, avg_speed_mph))
    results.sort(key=lambda r: (-r.overall, r.load_id))
    return results


def score_fleet(
    trucks: list[TruckInput],
    loads: list[LoadInput],
    diesel_usd_per_gal: float,
    avg_speed_mph: float = AVG_SPEED_MPH,
) -> dict[tuple[int, int], float]:
    """Score every feasible (truck_id, load_id) pair on one shared scale.

    rank_loads scales within one truck's choices, so its scores answer "which
    load is best for this truck" and cannot be added up across trucks. The fleet
    plan adds them, so it needs the scale taken over all pairs at once.
    """
    pairs = [
        (t.id, m) for t in trucks for m in _measure(t, loads, diesel_usd_per_gal, avg_speed_mph)
    ]
    scored = _score([m for _, m in pairs])
    return {(truck_id, r.load_id): r.overall for (truck_id, _), r in zip(pairs, scored)}
