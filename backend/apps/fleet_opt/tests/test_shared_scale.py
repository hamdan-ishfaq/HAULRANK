"""The fleet plan compares trucks, so their scores must share one scale."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assignments.models import Assignment
from apps.fleet.models import Carrier, Driver, Truck
from apps.fleet_opt.engine import run_optimize
from apps.loads.models import Load
from apps.scoring.engine import LoadInput, TruckInput, rank_loads, score_fleet


def _truck(id_, lat):
    return TruckInput(
        id=id_, equipment_type="dry_van", lat=lat, lon=-96.8, mpg=6.5,
        hos_hours_remaining=11, preferred_markets=[], no_go_markets=[],
    )


LOAD = LoadInput(
    id=10, origin_lat=32.8, origin_lon=-96.8, dest_lat=29.7, dest_lon=-95.3,
    dest_market="TX", miles=240, rate_usd=700, equipment_type="dry_van", est_transit_hours=4,
)


@pytest.mark.parametrize("solver", ["mip", "hungarian"])
def test_the_nearer_truck_gets_the_only_load(solver):
    # Scaled per truck, both score this load 1.0 and the far truck could win the tie.
    far, near = _truck(1, 35.0), _truck(2, 32.8)
    assert rank_loads(far, [LOAD], 3.8)[0].overall == rank_loads(near, [LOAD], 3.8)[0].overall
    result = run_optimize([far, near], [LOAD], 3.8, solver=solver)
    assert [(a.truck_id, a.load_id) for a in result.assignments] == [(2, 10)]


def test_one_truck_scores_match_the_ranking_screen():
    truck = _truck(1, 32.8)
    loads = [LOAD, LoadInput(**{**LOAD.__dict__, "id": 11, "rate_usd": 500, "origin_lat": 33.5})]
    ranked = {(1, r.load_id): r.overall for r in rank_loads(truck, loads, 3.8)}
    assert score_fleet([truck], loads, 3.8) == ranked


@pytest.mark.django_db
def test_plan_leaves_out_delivered_and_other_carriers_loads():
    def carrier(name):
        user = get_user_model().objects.create_user(username=name, password="x-pass-12345")
        c = Carrier.objects.create(name=name, owner=user)
        t = Truck.objects.create(
            carrier=c, equipment_type="dry_van", current_lat=32.8, current_lon=-96.8
        )
        Driver.objects.create(truck=t, hos_hours_remaining=11, home_base_lat=32.8, home_base_lon=-96.8)
        return user, t

    def load():
        start = timezone.now()
        fields = {k: v for k, v in LOAD.__dict__.items() if k != "id"}
        return Load.objects.create(
            **fields, pickup_window_start=start, pickup_window_end=start + timedelta(hours=8)
        )

    user, _ = carrier("ours")
    _, ours_second = carrier("spare")
    _, theirs = carrier("theirs")
    delivered, taken, free = load(), load(), load()
    Assignment.objects.create(load=delivered, truck=ours_second, status="delivered")
    Assignment.objects.create(load=taken, truck=theirs, status="accepted")

    api = APIClient()
    api.force_authenticate(user)
    response = api.post("/api/fleet/optimize/")
    assert response.status_code == 200
    assert [a["load_id"] for a in response.data["assignments"]] == [free.id]
