import hashlib
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.backhaul.engine import best_chain_for_top_outbounds, pair_beats_best_single
from apps.backhaul.models import TripChain
from apps.compliance.engine import CLEAR, SUSPENDED, WATCH
from apps.fleet.models import Truck
from apps.fleet.reliability import eligible_for_high_value
from apps.rates.models import LaneRateHistory, benchmark
from apps.scoring.candidates import return_candidates, truck_candidates
from apps.scoring.engine import ENGINE_VERSION, LoadInput, TruckInput, rank_loads
from apps.scoring.models import ScoreBreakdown, ScoreRun
from apps.weather.service import annotate_weather
from integrations.eia import get_diesel_usd_per_gal

CACHE_TTL = 120
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
logger = logging.getLogger(__name__)


def _rank_fingerprint(
    truck_in: TruckInput,
    loads: list[LoadInput],
    diesel: float,
    *,
    compliance_state: str,
) -> str:
    """Hash all fields that affect scoring/backhaul so rate edits bust the cache."""
    parts: list[str] = [
        f"v:{ENGINE_VERSION}",
        f"t:{truck_in.id}:{truck_in.equipment_type}:{truck_in.lat:.5f}:{truck_in.lon:.5f}"
        f":{truck_in.mpg}:{truck_in.hos_hours_remaining}"
        f":{','.join(truck_in.preferred_markets)}:{','.join(truck_in.no_go_markets)}"
        f":cs:{compliance_state}",
        f"d:{round(diesel, 4)}",
    ]
    for l in sorted(loads, key=lambda x: x.id):
        parts.append(
            f"l:{l.id}:{l.origin_lat:.5f}:{l.origin_lon:.5f}:{l.dest_lat:.5f}:{l.dest_lon:.5f}"
            f":{l.dest_market}:{l.miles}:{l.rate_usd}:{l.equipment_type}:{l.est_transit_hours}"
        )
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _cache_get(key: str):
    try:
        return cache.get(key)
    except Exception as exc:
        logger.warning("cache get failed for %s: %s", key, exc)
        return None


def _cache_set(key: str, value, ttl: int) -> None:
    try:
        cache.set(key, value, ttl)
    except Exception as exc:
        logger.warning("cache set failed for %s: %s", key, exc)


def _page_params(request) -> tuple[int, int] | None:
    try:
        limit = int(request.query_params.get("limit", DEFAULT_PAGE_SIZE))
        offset = int(request.query_params.get("offset", 0))
    except (TypeError, ValueError):
        return None
    if not 1 <= limit <= MAX_PAGE_SIZE or offset < 0:
        return None
    return limit, offset


def _score_and_store(
    truck: Truck,
    truck_in: TruckInput,
    load_ins: list[LoadInput],
    pool: list[LoadInput],
    diesel: float,
    compliance_state: str,
    high_value_ok: bool,
    driver_rel: float,
) -> dict:
    """Score the candidates, save every breakdown row in one insert, return the cacheable payload."""
    by_id = {l.id: l for l in load_ins}
    ranked = rank_loads(truck_in, load_ins, diesel)
    pair = best_chain_for_top_outbounds(truck_in, load_ins, diesel, return_pool=pool)
    beats = pair_beats_best_single(truck_in, load_ins, diesel, pair) if pair else False
    markets = {l.dest_market for l in load_ins}
    history_by_market: dict[str, list[float]] = {}
    for row in LaneRateHistory.objects.filter(dest_market__in=markets):
        history_by_market.setdefault(row.dest_market, []).append(row.avg_rate_per_mile)

    with transaction.atomic():
        run = ScoreRun.objects.create(truck=truck, diesel_usd_per_gal=diesel)
        breakdowns = []
        results = []
        for i, r in enumerate(ranked, start=1):
            load_obj = by_id[r.load_id]
            bench = benchmark(r.rate_per_mile, history_by_market.get(load_obj.dest_market, []))
            overall = r.overall + max(-0.05, min(0.05, bench["z_score"] * 0.02))
            # State machine is source of truth after poll; score gate is defense-in-depth.
            gated = not (high_value_ok and eligible_for_high_value(driver_rel, load_obj.rate_usd))
            breakdowns.append(
                ScoreBreakdown(
                    score_run=run,
                    load_id=r.load_id,
                    rate_per_mile_score=r.rate_per_mile_score,
                    deadhead_penalty=r.deadhead_penalty,
                    fuel_efficiency_score=r.fuel_efficiency_score,
                    hos_feasibility=r.hos_feasibility,
                    market_preference_score=r.market_preference_score,
                    overall=overall,
                    deadhead_miles=r.deadhead_miles,
                    rate_per_mile=r.rate_per_mile,
                    rank=i,
                )
            )
            results.append(
                {
                    "rank": i,
                    "load_id": r.load_id,
                    "origin_lat": load_obj.origin_lat,
                    "origin_lon": load_obj.origin_lon,
                    "dest_lat": load_obj.dest_lat,
                    "dest_lon": load_obj.dest_lon,
                    "dest_market": load_obj.dest_market,
                    "miles": load_obj.miles,
                    "rate_usd": load_obj.rate_usd,
                    "est_transit_hours": load_obj.est_transit_hours,
                    "overall": overall,
                    "rate_per_mile_score": r.rate_per_mile_score,
                    "deadhead_penalty": r.deadhead_penalty,
                    "fuel_efficiency_score": r.fuel_efficiency_score,
                    "hos_feasibility": r.hos_feasibility,
                    "market_preference_score": r.market_preference_score,
                    "deadhead_miles": r.deadhead_miles,
                    "rate_per_mile": r.rate_per_mile,
                    "rate_benchmark": bench,
                    "compliance_gated": gated,
                    "compliance_state": compliance_state,
                    "driver_reliability": driver_rel,
                }
            )
        ScoreBreakdown.objects.bulk_create(breakdowns, batch_size=500)
        results = [row for row in results if not row["compliance_gated"]]
        for i, row in enumerate(results, start=1):
            row["rank"] = i
        best_pair = None
        if pair and beats:
            TripChain.objects.create(
                outbound_id=pair.outbound_id,
                return_load_id=pair.return_id,
                combined_score=pair.combined_score,
                total_deadhead_miles=pair.total_deadhead_miles,
                total_hours=pair.total_hours,
                total_rate_usd=pair.total_rate_usd,
            )
            best_pair = {
                "outbound_id": pair.outbound_id,
                "return_id": pair.return_id,
                "combined_score": pair.combined_score,
                "total_deadhead_miles": pair.total_deadhead_miles,
                "total_hours": pair.total_hours,
                "total_rate_usd": pair.total_rate_usd,
                "beats_best_single": True,
                "metric": "net_usd_per_hour",
            }

    return {
        "score_run_id": run.id,
        "truck_id": truck.id,
        "diesel_usd_per_gal": diesel,
        "compliance_state": compliance_state,
        "results": results,
        "best_pair": best_pair,
        "demo_load_id": ranked[0].load_id if getattr(settings, "WEATHER_DEMO", False) and ranked else None,
    }


def _page_response(payload: dict, limit: int, offset: int) -> dict:
    rows = payload["results"]
    head = rows[:1]
    page = rows[offset : offset + limit]
    # One weather pass over the head row and this page only; cache reads, no provider calls.
    annotated = annotate_weather(head + page, demo_load_id=payload["demo_load_id"])
    next_offset = offset + limit if offset + limit < len(rows) else None
    return {
        "score_run_id": payload["score_run_id"],
        "truck_id": payload["truck_id"],
        "diesel_usd_per_gal": payload["diesel_usd_per_gal"],
        "compliance_state": payload["compliance_state"],
        "total": len(rows),
        "limit": limit,
        "offset": offset,
        "next_offset": next_offset,
        "results": annotated[len(head) :],
        "best_single": annotated[0] if annotated else None,
        "best_pair": payload["best_pair"],
    }


class RankView(APIView):
    def post(self, request):
        truck_id_raw = request.query_params.get("truck_id") or request.data.get("truck_id")
        if truck_id_raw is None or truck_id_raw == "":
            return Response({"detail": "truck_id required"}, status=400)
        try:
            truck_id = int(truck_id_raw)
        except (TypeError, ValueError):
            return Response({"detail": "truck_id must be an integer"}, status=400)
        page = _page_params(request)
        if page is None:
            return Response(
                {"detail": f"limit must be 1-{MAX_PAGE_SIZE} and offset must be 0 or more"},
                status=400,
            )
        limit, offset = page

        try:
            truck = Truck.objects.select_related("driver", "carrier").get(
                pk=truck_id, carrier__owner=request.user
            )
        except Truck.DoesNotExist:
            return Response({"detail": "Truck not found"}, status=404)

        if not hasattr(truck, "driver"):
            return Response({"detail": "Truck has no driver"}, status=400)

        driver = truck.driver
        compliance_state = driver.compliance_state or CLEAR
        if compliance_state == SUSPENDED:
            return Response(
                {
                    "detail": "Driver compliance suspended — dispatch eligibility revoked",
                    "compliance_state": SUSPENDED,
                    "compliance_reason": driver.compliance_reason,
                    "driver_reliability": driver.reliability_score,
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        diesel = get_diesel_usd_per_gal()
        truck_in = TruckInput(
            id=truck.id,
            equipment_type=truck.equipment_type,
            lat=truck.current_lat,
            lon=truck.current_lon,
            mpg=truck.mpg,
            hos_hours_remaining=driver.hos_hours_remaining,
            preferred_markets=list(driver.preferred_markets or []),
            no_go_markets=list(driver.no_go_markets or []),
        )
        load_ins = truck_candidates(truck_in)
        by_id = {l.id: l for l in load_ins}
        ranked_top = rank_loads(truck_in, load_ins, diesel)[:5]
        pool = return_candidates([by_id[r.load_id] for r in ranked_top], truck.equipment_type)
        cache_key = (
            f"rank:{truck.id}:{_rank_fingerprint(truck_in, load_ins + pool, diesel, compliance_state=compliance_state)}"
        )
        payload = _cache_get(cache_key)
        if payload is not None:
            return Response(_page_response(payload, limit, offset))

        payload = _score_and_store(
            truck,
            truck_in,
            load_ins,
            pool,
            diesel,
            compliance_state,
            high_value_ok=compliance_state in (CLEAR, WATCH),
            driver_rel=driver.reliability_score,
        )
        _cache_set(cache_key, payload, CACHE_TTL)
        return Response(_page_response(payload, limit, offset), status=status.HTTP_201_CREATED)
