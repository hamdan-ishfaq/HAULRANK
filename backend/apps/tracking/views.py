from rest_framework.response import Response
from rest_framework.views import APIView

from . import service
from .serializers import PositionBatchSerializer


class PositionBatchView(APIView):
    def post(self, request):
        ser = PositionBatchSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return Response(service.ingest(request.user, ser.validated_data["positions"]))


class TruckLatestView(APIView):
    def get(self, request):
        return Response({"trucks": service.latest_for_user(request.user)})
