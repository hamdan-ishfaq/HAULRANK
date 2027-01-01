from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assignments.models import Assignment
from apps.fleet.models import Carrier, Truck
from apps.loads.models import Load
from apps.tracking.models import TruckPosition

URL = "/api/tracking/simulate/"


def world(username):
    user = get_user_model().objects.create_user(username=username, password="test-pass-123")
    carrier = Carrier.objects.create(name=username, owner=user)
    truck = Truck.objects.create(carrier=carrier, equipment_type="dry_van", current_lat=32.0, current_lon=-96.0, mpg=6.5)
    start = timezone.now()
    load = Load.objects.create(
        origin_lat=32.0, origin_lon=-96.0, dest_lat=30.0, dest_lon=-94.0, dest_market="TX",
        miles=200, rate_usd=800, equipment_type="dry_van",
        pickup_window_start=start, pickup_window_end=start + timedelta(hours=6), est_transit_hours=4,
    )
    assignment = Assignment.objects.create(load=load, truck=truck, status="dispatched")
    client = APIClient()
    client.force_authenticate(user)
    return client, assignment


class SimulateTests(TestCase):
    def test_demo_account_gets_a_flagged_fix_on_the_way(self):
        client, assignment = world("demo")
        res = client.post(URL, {"assignment": assignment.id, "progress": 0.5}, format="json")
        self.assertEqual(res.status_code, 200)
        fix = TruckPosition.objects.get()
        self.assertTrue(fix.simulated)
        self.assertEqual((fix.latitude, fix.longitude), (31.0, -95.0))

    def test_other_accounts_and_other_peoples_trucks_are_refused(self):
        real, own = world("real-carrier")
        res = real.post(URL, {"assignment": own.id, "progress": 1}, format="json")
        self.assertEqual(res.status_code, 403)
        demo, _ = world("demo")
        res = demo.post(URL, {"assignment": own.id, "progress": 1}, format="json")
        self.assertEqual(res.status_code, 404)
        self.assertFalse(TruckPosition.objects.exists())
