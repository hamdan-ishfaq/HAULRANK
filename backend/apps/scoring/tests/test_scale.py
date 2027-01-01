"""Ranking at scale: bounding-box prefilter, equivalence with the full scan, query count, paging."""

import random
from datetime import timedelta
from math import asin, degrees

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assignments.models import Assignment
from apps.backhaul.engine import best_chain_for_top_outbounds
from apps.fleet.models import Carrier, Driver, Truck
from apps.loads.models import Load
from apps.scoring import candidates
from apps.scoring.candidates import return_candidates, to_load_input, truck_candidates
from apps.scoring.engine import AVG_SPEED_MPH, TruckInput, rank_loads
from apps.weather import tasks as weather_tasks
from integrations import openweather
from integrations.distance import bbox_for_radius, haversine_miles

User = get_user_model()


def _in_boxes(lat, lon, boxes):
    return any(a <= lat <= b and c <= lon <= d for a, b, c, d in boxes)


def test_bbox_covers_every_point_within_radius():
    rng = random.Random(7)
    centers = [(32.7, -97.3), (0.0, 179.6), (0.0, -179.8), (89.2, 10.0), (-88.5, -40.0), (60.0, 179.9)]
    for lat0, lon0 in centers:
        for radius in (0.0, 30.0, 250.0, 600.0, 1500.0):
            boxes = bbox_for_radius(lat0, lon0, radius)
            for _ in range(4000):
                # Uniform points on the sphere, so poles and the dateline get sampled too.
                lat = degrees(asin(rng.uniform(-1, 1)))
                lon = rng.uniform(-180, 180)
                if haversine_miles(lat0, lon0, lat, lon) <= radius:
                    assert _in_boxes(lat, lon, boxes), (lat0, lon0, radius, lat, lon)


def test_bbox_wraps_dateline_and_covers_pole():
    assert len(bbox_for_radius(0.0, 179.9, 100)) == 2
    assert len(bbox_for_radius(0.0, -179.9, 100)) == 2
    assert len(bbox_for_radius(0.0, 10.0, 100)) == 1
    (only,) = bbox_for_radius(89.5, 0.0, 100)
    assert only[2:] == (-180.0, 180.0)


@pytest.fixture
def carrier(db):
    user = User.objects.create_user(username="scale_user", password="test-pass-123")
    return Carrier.objects.create(name="Scale", owner=user), user


def _make_truck(carrier, lat, lon, hos, equipment="dry_van"):
    truck = Truck.objects.create(
        carrier=carrier, equipment_type=equipment, current_lat=lat, current_lon=lon, mpg=6.5
    )
    Driver.objects.create(
        truck=truck,
        hos_hours_remaining=hos,
        home_base_lat=lat,
        home_base_lon=lon,
        preferred_markets=["TX"],
        no_go_markets=[],
    )
    return truck


def _random_loads(rng, n, centers):
    start = timezone.now()
    loads = []
    for _ in range(n):
        clat, clon = rng.choice(centers)
        olat = max(-89.9, min(89.9, clat + rng.uniform(-12, 12)))
        olon = clon + rng.uniform(-12, 12)
        olon = (olon + 180) % 360 - 180
        miles = rng.uniform(50, 1200)
        loads.append(
            Load(
                origin_lat=olat,
                origin_lon=olon,
                dest_lat=max(-89.9, min(89.9, olat + rng.uniform(-8, 8))),
                dest_lon=(olon + rng.uniform(-8, 8) + 180) % 360 - 180,
                dest_market=rng.choice(["TX", "OK", "KS", "NM"]),
                miles=miles,
                rate_usd=miles * rng.uniform(1.4, 3.6),
                equipment_type=rng.choice(["dry_van", "dry_van", "reefer"]),
                pickup_window_start=start,
                pickup_window_end=start + timedelta(hours=6),
                est_transit_hours=miles / AVG_SPEED_MPH,
            )
        )
    Load.objects.bulk_create(loads)
    return list(Load.objects.order_by("id"))


def _near_loads(rng, n, lat=32.7, lon=-97.3):
    """Loads a truck with 11 h can always reach: dry van, short haul, origin within ~100 miles."""
    start = timezone.now()
    Load.objects.bulk_create(
        Load(
            origin_lat=lat + rng.uniform(-1, 1),
            origin_lon=lon + rng.uniform(-1, 1),
            dest_lat=lat + rng.uniform(-3, 3),
            dest_lon=lon + rng.uniform(-3, 3),
            dest_market="TX",
            miles=200,
            rate_usd=1000 + rng.uniform(0, 300),
            equipment_type="dry_van",
            pickup_window_start=start,
            pickup_window_end=start + timedelta(hours=6),
            est_transit_hours=4,
        )
        for _ in range(n)
    )


@pytest.mark.django_db
def test_prefiltered_ranking_equals_full_scan(carrier):
    owner, _user = carrier
    rng = random.Random(2027)
    # Clusters include the dateline and a high-latitude region to exercise wrap and boxes.
    centers = [(32.7, -97.3), (40.0, -75.0), (47.0, 179.5), (64.0, -150.0), (70.0, 20.0)]
    loads = _random_loads(rng, 400, centers)
    taken = rng.sample(loads, 60)
    assign_truck = _make_truck(owner, 10, 10, 11)
    statuses = [Assignment.Status.ACCEPTED, Assignment.Status.DISPATCHED, Assignment.Status.DELIVERED]
    for i, load in enumerate(taken):
        Assignment.objects.create(load=load, truck=assign_truck, status=statuses[i % 3])
    taken_ids = {l.id for l in taken}
    open_all = [to_load_input(l) for l in loads if l.id not in taken_ids]

    for _ in range(12):
        clat, clon = rng.choice(centers)
        truck = TruckInput(
            id=1,
            equipment_type=rng.choice(["dry_van", "reefer"]),
            lat=clat + rng.uniform(-3, 3),
            lon=((clon + rng.uniform(-3, 3)) + 180) % 360 - 180,
            mpg=rng.uniform(5, 8),
            hos_hours_remaining=rng.uniform(0, 11),
            preferred_markets=["TX"],
            no_go_markets=[],
        )
        diesel = rng.uniform(3.0, 5.0)

        reference = rank_loads(truck, open_all, diesel)
        cands = truck_candidates(truck)
        assert rank_loads(truck, cands, diesel) == reference

        top = [l for l in open_all if l.id in {r.load_id for r in reference[:5]}]
        pool = return_candidates(top, truck.equipment_type)
        ref_pair = best_chain_for_top_outbounds(truck, open_all, diesel)
        new_pair = best_chain_for_top_outbounds(truck, cands, diesel, return_pool=pool)
        assert new_pair == ref_pair


@pytest.mark.django_db
def test_taken_loads_are_not_candidates(carrier):
    owner, _ = carrier
    truck_row = _make_truck(owner, 32.7, -97.3, 11)
    _near_loads(random.Random(1), 3)
    accepted, delivered, offered = Load.objects.order_by("id")
    Assignment.objects.create(load=accepted, truck=truck_row, status=Assignment.Status.ACCEPTED)
    Assignment.objects.create(load=delivered, truck=truck_row, status=Assignment.Status.DELIVERED)
    Assignment.objects.create(load=offered, truck=truck_row, status=Assignment.Status.OFFERED)
    ids = {c.id for c in truck_candidates(_truck_input(truck_row))}
    assert ids == {offered.id}


def _truck_input(truck):
    d = truck.driver
    return TruckInput(
        id=truck.id,
        equipment_type=truck.equipment_type,
        lat=truck.current_lat,
        lon=truck.current_lon,
        mpg=truck.mpg,
        hos_hours_remaining=d.hos_hours_remaining,
        preferred_markets=list(d.preferred_markets),
        no_go_markets=list(d.no_go_markets),
    )


@pytest.mark.django_db
def test_candidate_query_uses_origin_index(carrier):
    if connection.vendor != "postgresql":
        pytest.skip("EXPLAIN index check needs PostgreSQL")
    owner, _ = carrier
    truck = _make_truck(owner, 32.7, -97.3, 11)
    rng = random.Random(3)
    _random_loads(rng, 2000, [(32.7, -97.3), (40.0, -75.0)])
    qs = candidates.truck_candidates_qs(_truck_input(truck))
    with connection.cursor() as cur:
        cur.execute("SET LOCAL enable_seqscan = off")
        plan = qs.explain()
    assert "load_origin_latlon_idx" in plan, plan


def _post_rank(client, truck):
    return client.post(f"/api/rank/?truck_id={truck.id}")


def _select_count(queries):
    return sum(1 for q in queries if q["sql"].lstrip().upper().startswith("SELECT"))


@pytest.mark.django_db
def test_rank_query_count_does_not_grow_with_loads(carrier, monkeypatch):
    owner, user = carrier
    monkeypatch.setattr(openweather, "_from_open_meteo", lambda *a, **k: None)
    truck = _make_truck(owner, 32.7, -97.3, 11)
    client = APIClient()
    client.force_authenticate(user=user)
    rng = random.Random(5)

    counts = []
    for n in (10, 150):
        cache.clear()
        Load.objects.all().delete()
        _near_loads(rng, n)
        with CaptureQueriesContext(connection) as ctx:
            res = _post_rank(client, truck)
        assert res.status_code == 201
        counts.append(_select_count(ctx.captured_queries))
    assert counts[0] == counts[1], counts


@pytest.mark.django_db
def test_rank_pages_are_stable_and_complete(carrier):
    owner, user = carrier
    truck = _make_truck(owner, 32.7, -97.3, 11)
    _near_loads(random.Random(9), 120)
    client = APIClient()
    client.force_authenticate(user=user)
    cache.clear()

    first = client.post(f"/api/rank/?truck_id={truck.id}").data
    assert len(first["results"]) == 50
    assert first["next_offset"] == 50
    assert first["total"] >= 51
    everything = client.post(f"/api/rank/?truck_id={truck.id}&limit=200").data
    assert [r["load_id"] for r in first["results"]] == [
        r["load_id"] for r in everything["results"][:50]
    ]
    seen = []
    offset = 0
    while offset is not None:
        page = client.post(f"/api/rank/?truck_id={truck.id}&limit=50&offset={offset}").data
        seen += [r["load_id"] for r in page["results"]]
        offset = page["next_offset"]
    assert seen == [r["load_id"] for r in everything["results"]]
    assert [r["rank"] for r in everything["results"]] == list(range(1, len(seen) + 1))
    assert client.post(f"/api/rank/?truck_id={truck.id}&limit=0").status_code == 400
    assert client.post(f"/api/rank/?truck_id={truck.id}&offset=-1").status_code == 400


@pytest.mark.django_db
def test_weather_never_blocks_ranking(carrier, monkeypatch):
    owner, user = carrier
    truck = _make_truck(owner, 32.7, -97.3, 11)
    _near_loads(random.Random(11), 20)

    def no_network(*_a, **_k):
        raise AssertionError("weather provider called inside a ranking request")

    monkeypatch.setattr(openweather, "_from_open_meteo", no_network)
    monkeypatch.setattr(openweather, "_from_openweather", no_network)
    monkeypatch.setattr(weather_tasks.refresh_route_weather, "apply_async", no_network)
    client = APIClient()
    client.force_authenticate(user=user)
    cache.clear()
    res = client.post(f"/api/rank/?truck_id={truck.id}")
    assert res.status_code == 201
    assert res.data["best_single"]["weather_status"] == "pending"
    assert res.data["best_single"]["weather_reason"] == "Weather not available yet"


@pytest.mark.django_db
def test_cached_weather_is_used_and_missing_routes_queue_once(carrier, monkeypatch):
    owner, user = carrier
    truck = _make_truck(owner, 32.7, -97.3, 11)
    _near_loads(random.Random(12), 5)
    queued = []
    monkeypatch.setattr(
        weather_tasks.refresh_route_weather, "apply_async", lambda args, retry: queued.append(args)
    )
    monkeypatch.setattr("django.conf.settings.WEATHER_REFRESH_ASYNC", True, raising=False)
    client = APIClient()
    client.force_authenticate(user=user)
    cache.clear()
    first = client.post(f"/api/rank/?truck_id={truck.id}").data
    best = first["best_single"]
    assert best["weather_status"] == "pending"
    assert len(queued) == len({tuple(r) for r in queued}) == len(first["results"])
    # Second request finds the pending marks and queues nothing new.
    client.post(f"/api/rank/?truck_id={truck.id}")
    assert len(queued) == len(first["results"])

    key = openweather.route_cache_key(
        best["origin_lat"], best["origin_lon"], best["dest_lat"], best["dest_lon"]
    )
    cache.set(key, {"active": True, "reason": "Open-Meteo: WMO 95", "severity": 0.4, "status": "severe"}, 60)
    again = client.post(f"/api/rank/?truck_id={truck.id}").data
    assert again["best_single"]["weather_status"] == "severe"
    assert again["best_single"]["weather_risk"] is True
