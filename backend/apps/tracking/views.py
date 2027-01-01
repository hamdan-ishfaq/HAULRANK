from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assignments.models import Assignment

from . import service
from .serializers import PositionBatchSerializer, SimulateSerializer


class PositionBatchView(APIView):
    def post(self, request):
        ser = PositionBatchSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return Response(service.ingest(request.user, ser.validated_data["positions"]))


class TruckLatestView(APIView):
    def get(self, request):
        return Response({"trucks": service.latest_for_user(request.user)})


class SimulateView(APIView):
    """The public demo has no phones, so its account may move its own trucks.

    Fixes are always flagged simulated. No other account can use this.
    """

    def post(self, request):
        if request.user.username != settings.DEMO_USERNAME:
            return Response({"detail": "Only the demo account can simulate a drive."}, status=403)
        ser = SimulateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        assignment = get_object_or_404(
            Assignment.objects.select_related("truck", "load"),
            pk=ser.validated_data["assignment"],
            truck__carrier__owner=request.user,
            status=Assignment.Status.DISPATCHED,
        )
        # The loaded leg, pickup to drop-off: visible even if it ends where the truck started.
        pickup = (assignment.load.origin_lat, assignment.load.origin_lon)
        service.simulate_fix(assignment, ser.validated_data["progress"], start=pickup).save()
        return Response({"received": 1})
