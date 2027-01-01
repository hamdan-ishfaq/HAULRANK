from datetime import timedelta
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assignments.models import Assignment
from apps.fleet.models import Carrier, Truck
from apps.loads.models import Load
from apps.tracking.models import TruckPosition

User = get_user_model()
BATCH = "/api/tracking/positions/"
LATEST = "/api/tracking/trucks/"
DALLAS = (32.7767, -96.7970)
HOUSTON = (29.7604, -95.3698)


def _truck(carrier, lat=DALLAS[0], lon=DALLAS[1]):
    return Truck.objects.create(
        carrier=carrier, equipment_type="dry_van", current_lat=lat, current_lon=lon
    )


def _load(dest=HOUSTON):
    return Load.objects.create(
        origin_lat=DALLAS[0], origin_lon=DALLAS[1], dest_lat=dest[0], dest_lon=dest[1],
        dest_market="TX", miles=240.0, rate_usd=900.0, equipment_type="dry_van",
        pickup_window_start=timezone.now(), pickup_window_end=timezone.now(),
        est_transit_hours=4.4,
    )


@pytest.fixture
def fleet(db):
    owner = User.objects.create_user(username="owner", password="x")
    other = User.objects.create_user(username="other", password="x")
    carrier = Carrier.objects.create(name="Mine", owner=owner)
    other_carrier = Carrier.objects.create(name="Theirs", owner=other)
    truck = _truck(carrier)
    their_truck = _truck(other_carrier)
    load = _load()
    Assignment.objects.create(load=load, truck=truck, status="dispatched")
    client = APIClient()
    client.force_authenticate(owner)
    return {"owner": owner, "other": other, "truck": truck, "their_truck": their_truck,
            "load": load, "client": client}


def _fix(truck_id, when=None, lat=DALLAS[0], lon=DALLAS[1], **extra):
    return {"truck": truck_id, "latitude": lat, "longitude": lon,
            "recorded_at": (when or timezone.now() - timedelta(seconds=30)).isoformat(), **extra}


@pytest.mark.django_db
def test_ownership_rejects_other_users_truck(fleet):
    res = fleet["client"].post(BATCH, {"positions": [_fix(fleet["their_truck"].id)]}, format="json")
    assert res.status_code == 200
    assert res.json()["received"] == 0
    assert res.json()["rejected"][0]["reason"] == "truck not found"
    assert not TruckPosition.objects.exists()


@pytest.mark.django_db
def test_resend_of_same_batch_is_harmless(fleet):
    batch = {"positions": [_fix(fleet["truck"].id, when=timezone.now() - timedelta(minutes=1))]}
    first = fleet["client"].post(BATCH, batch, format="json")
    second = fleet["client"].post(BATCH, batch, format="json")
    assert first.status_code == second.status_code == 200
    assert TruckPosition.objects.count() == 1


@pytest.mark.django_db
def test_future_times_are_rejected(fleet):
    future = timezone.now() + timedelta(minutes=10)
    near = timezone.now() + timedelta(seconds=20)  # inside the one-minute clock allowance
    res = fleet["client"].post(
        BATCH,
        {"positions": [_fix(fleet["truck"].id, when=future), _fix(fleet["truck"].id, when=near)]},
        format="json",
    )
    body = res.json()
    assert body["received"] == 1
    assert body["rejected"] == [
        {"index": 0, "truck": fleet["truck"].id, "reason": "recorded_at is in the future"}
    ]


@pytest.mark.django_db
def test_no_active_assignment_means_no_position(fleet):
    idle = _truck(fleet["owner"].carrier)
    offered = _truck(fleet["owner"].carrier)
    Assignment.objects.create(load=_load(), truck=offered, status="offered")
    res = fleet["client"].post(
        BATCH, {"positions": [_fix(idle.id), _fix(offered.id)]}, format="json"
    )
    assert res.json()["received"] == 0
    assert {r["truck"] for r in res.json()["rejected"]} == {idle.id, offered.id}
    assert not TruckPosition.objects.exists()


@pytest.mark.django_db
def test_out_of_range_coordinates_fail_the_batch(fleet):
    res = fleet["client"].post(BATCH, {"positions": [_fix(fleet["truck"].id, lat=95)]}, format="json")
    assert res.status_code == 400
    assert not TruckPosition.objects.exists()


@pytest.mark.django_db
def test_phone_cannot_mark_a_fix_as_simulated(fleet):
    fleet["client"].post(BATCH, {"positions": [_fix(fleet["truck"].id, simulated=True)]}, format="json")
    assert TruckPosition.objects.get().simulated is False


@pytest.mark.django_db
def test_late_old_fix_never_replaces_newest(fleet):
    now = timezone.now()
    truck_id = fleet["truck"].id
    fleet["client"].post(BATCH, {"positions": [_fix(truck_id, when=now - timedelta(minutes=2), lat=31.0)]}, format="json")
    # A phone without signal sends an older fix after a newer one.
    fleet["client"].post(BATCH, {"positions": [_fix(truck_id, when=now - timedelta(minutes=9), lat=10.0)]}, format="json")
    res = fleet["client"].get(LATEST).json()["trucks"]
    row = next(t for t in res if t["truck"] == truck_id)
    assert row["position"]["latitude"] == 31.0
    assert row["position"]["age_seconds"] >= 120


@pytest.mark.django_db
def test_latest_returns_eta_and_suggest_delivered_near_destination(fleet):
    truck_id = fleet["truck"].id
    near_dest = HOUSTON[0] + 0.01, HOUSTON[1]
    fleet["client"].post(BATCH, {"positions": [_fix(truck_id, lat=near_dest[0], lon=near_dest[1])]}, format="json")
    row = next(t for t in fleet["client"].get(LATEST).json()["trucks"] if t["truck"] == truck_id)
    assert row["assignment"]["status"] == "dispatched"
    assert row["assignment"]["distance_to_dest_mi"] < 5
    assert row["assignment"]["eta"] is not None
    assert row["assignment"]["suggest_delivered"] is True


@pytest.mark.django_db
def test_suggest_delivered_needs_dispatched_and_fresh_fix(fleet):
    truck_id = fleet["truck"].id
    Assignment.objects.filter(truck_id=truck_id).update(status="accepted")
    fleet["client"].post(BATCH, {"positions": [_fix(truck_id, lat=HOUSTON[0], lon=HOUSTON[1])]}, format="json")
    row = next(t for t in fleet["client"].get(LATEST).json()["trucks"] if t["truck"] == truck_id)
    assert row["assignment"]["suggest_delivered"] is False


@pytest.mark.django_db
def test_latest_is_scoped_to_the_caller(fleet):
    res = fleet["client"].get(LATEST).json()["trucks"]
    assert [t["truck"] for t in res] == [fleet["truck"].id]


@pytest.mark.django_db
def test_retention_deletes_only_positions_older_than_30_days(fleet):
    now = timezone.now()
    TruckPosition.objects.create(truck=fleet["truck"], latitude=1, longitude=1, recorded_at=now - timedelta(days=31))
    TruckPosition.objects.create(truck=fleet["truck"], latitude=1, longitude=1, recorded_at=now - timedelta(days=29))
    call_command("prune_positions", stdout=StringIO())
    assert list(TruckPosition.objects.values_list("recorded_at", flat=True)) == [
        now - timedelta(days=29)
    ]


@pytest.mark.django_db
def test_simulator_flags_fixes_and_ends_at_destination(fleet):
    call_command("simulate_positions", "--force", "--username", "owner", "--steps", "4", stdout=StringIO())
    fixes = list(TruckPosition.objects.order_by("recorded_at"))
    assert len(fixes) == 4
    assert all(f.simulated for f in fixes)
    assert fixes[-1].latitude == pytest.approx(HOUSTON[0])


@pytest.mark.django_db
@override_settings(DEBUG=False)
def test_simulator_refuses_without_force_when_debug_off(fleet):
    with pytest.raises(CommandError):
        call_command("simulate_positions", stdout=StringIO())
    assert not TruckPosition.objects.exists()
