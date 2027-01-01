from django.db import models
from django.db.models import Q

from apps.fleet.models import Truck


class TruckPosition(models.Model):
    """One GPS fix from a driver's phone.

    recorded_at is the phone's clock when the fix was taken. received_at is
    the server clock when it arrived. The unique (truck, recorded_at) pair
    makes a resend harmless; its index also serves "newest fix per truck".
    """

    truck = models.ForeignKey(Truck, on_delete=models.CASCADE, related_name="positions")
    latitude = models.FloatField()
    longitude = models.FloatField()
    recorded_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)
    # Set only by the demo simulator. The API never accepts it from a phone.
    simulated = models.BooleanField(default=False)

    class Meta:
        ordering = ["-recorded_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["truck", "recorded_at"], name="uniq_truck_position_time"
            ),
            models.CheckConstraint(
                condition=Q(latitude__gte=-90, latitude__lte=90),
                name="truck_position_lat_range",
            ),
            models.CheckConstraint(
                condition=Q(longitude__gte=-180, longitude__lte=180),
                name="truck_position_lon_range",
            ),
        ]

    def __str__(self) -> str:
        return f"truck#{self.truck_id} @ {self.recorded_at:%Y-%m-%dT%H:%M:%SZ}"
