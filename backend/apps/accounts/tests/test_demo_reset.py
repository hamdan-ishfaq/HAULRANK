"""The shared demo account starts fresh when nobody has used it for a while."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assignments.models import Assignment
from apps.fleet.models import Carrier, Truck
from apps.loads.models import Load
from apps.tracking.models import TruckPosition

PASSWORD = "test-pass-123"


@pytest.fixture(autouse=True)
def _no_throttle_carry_over():
    cache.clear()


def _offer(username, minutes_ago, **entry):
    user = get_user_model().objects.create_user(username=username, password=PASSWORD)
    truck = Truck.objects.create(
        carrier=Carrier.objects.create(name=username, owner=user),
        equipment_type="dry_van", current_lat=32.0, current_lon=-96.0, mpg=6.5,
    )
    now = timezone.now()
    load = Load.objects.create(
        origin_lat=32.0, origin_lon=-96.0, dest_lat=30.0, dest_lon=-94.0, dest_market="TX", miles=200,
        rate_usd=800, equipment_type="dry_van", pickup_window_start=now,
        pickup_window_end=now + timedelta(hours=6), est_transit_hours=4,
    )
    at = (now - timedelta(minutes=minutes_ago)).isoformat()
    return Assignment.objects.create(
        load=load, truck=truck, status="dispatched", status_history=[{"status": "dispatched", "at": at, **entry}]
    )


def _sign_in(username, password=PASSWORD):
    return APIClient().post("/api/auth/token/", {"username": username, "password": password}).status_code


@pytest.mark.django_db
def test_an_idle_demo_is_cleared_and_other_accounts_are_not():
    demo, other = _offer("demo", 31), _offer("owner", 500)
    assert _sign_in("demo") == 200
    assert not Assignment.objects.filter(pk=demo.pk).exists()
    assert Load.objects.filter(pk=demo.load_id).exists()
    assert _sign_in("owner") == 200
    assert Assignment.objects.filter(pk=other.pk).exists()


@pytest.mark.django_db
def test_a_visitor_in_the_middle_of_the_demo_keeps_it():
    offer = _offer("demo", 5)
    assert _sign_in("demo") == 200
    assert Assignment.objects.filter(pk=offer.pk).exists()


@pytest.mark.django_db
def test_a_drive_in_progress_counts_as_use():
    offer = _offer("demo", 60)
    TruckPosition.objects.create(
        truck=offer.truck, latitude=31, longitude=-95, recorded_at=timezone.now(), simulated=True
    )
    assert _sign_in("demo") == 200
    assert Assignment.objects.filter(pk=offer.pk).exists()


@pytest.mark.django_db
def test_seeded_locks_stay_and_a_failed_sign_in_clears_nothing():
    lock = _offer("demo", 500, by="seed_brownfield")
    assert _sign_in("demo") == 200
    Assignment.objects.filter(pk=lock.pk).update(
        status_history=[{"status": "dispatched", "at": (timezone.now() - timedelta(days=1)).isoformat()}]
    )
    assert _sign_in("demo", "wrong") == 401
    assert Assignment.objects.filter(pk=lock.pk).exists()
