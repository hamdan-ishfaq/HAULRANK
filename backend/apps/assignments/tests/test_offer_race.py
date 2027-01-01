import threading
import unittest
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assignments.models import Assignment
from apps.assignments.serializers import AssignmentSerializer
from apps.fleet.models import Carrier, Driver, Truck
from apps.loads.models import Load

User = get_user_model()

PG_ONLY = unittest.skipUnless(
    connection.vendor == "postgresql",
    "needs PostgreSQL: the race depends on the real partial unique index and its "
    "constraint name (SQLite does not report constraint names)",
)


def make_world():
    user = User.objects.create_user(username="dispatcher", password="test-pass-123")
    carrier = Carrier.objects.create(name="Race Co", owner=user)
    trucks = []
    for _ in range(2):
        truck = Truck.objects.create(
            carrier=carrier,
            equipment_type="dry_van",
            current_lat=32.7767,
            current_lon=-96.7970,
            mpg=6.5,
        )
        Driver.objects.create(
            truck=truck,
            hos_hours_remaining=11.0,
            home_base_lat=32.7767,
            home_base_lon=-96.7970,
            preferred_markets=["TX"],
            no_go_markets=[],
        )
        trucks.append(truck)
    start = timezone.now()
    load = Load.objects.create(
        origin_lat=32.8,
        origin_lon=-96.8,
        dest_lat=29.7,
        dest_lon=-95.3,
        dest_market="TX",
        miles=240,
        rate_usd=900,
        equipment_type="dry_van",
        pickup_window_start=start,
        pickup_window_end=start + timedelta(hours=6),
        est_transit_hours=5,
    )
    return user, load, trucks


class OfferDuplicateTests(TestCase):
    def test_unrelated_integrity_error_is_not_hidden(self):
        user, load, trucks = make_world()
        client = APIClient()
        client.force_authenticate(user)
        with mock.patch.object(Assignment, "save", side_effect=IntegrityError("boom")):
            resp = client.post(
                "/api/assignments/",
                {"load": load.id, "truck": trucks[0].id},
                format="json",
            )
        self.assertEqual(resp.status_code, 500)
        self.assertFalse(Assignment.objects.exists())


@PG_ONLY
class OfferRaceTests(TransactionTestCase):
    def test_two_dispatchers_one_gets_201_the_other_409(self):
        user, load, trucks = make_world()
        # Both offers pass the "load is free" check before either one inserts,
        # so the database constraint is the only thing that can stop the second.
        barrier = threading.Barrier(2, timeout=10)
        real_validate = AssignmentSerializer.validate

        def validate_then_wait(serializer, attrs):
            result = real_validate(serializer, attrs)
            barrier.wait()
            return result

        outcomes = []

        def offer(truck):
            try:
                client = APIClient()
                client.force_authenticate(user)
                resp = client.post(
                    "/api/assignments/",
                    {"load": load.id, "truck": truck.id},
                    format="json",
                )
                outcomes.append((resp.status_code, resp.json()))
            except Exception as exc:  # reported below as a failed outcome
                outcomes.append(("exception", type(exc).__name__))
            finally:
                connection.close()

        with mock.patch.object(AssignmentSerializer, "validate", validate_then_wait):
            threads = [threading.Thread(target=offer, args=(t,)) for t in trucks]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=30)

        codes = sorted(o[0] for o in outcomes)
        self.assertEqual(codes, [201, 409], outcomes)
        loser = next(body for code, body in outcomes if code == 409)
        self.assertEqual(loser["code"], "load_already_taken")
        self.assertEqual(Assignment.objects.filter(load=load).count(), 1)
