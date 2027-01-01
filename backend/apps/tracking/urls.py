from django.urls import path

from .views import PositionBatchView, SimulateView, TruckLatestView

urlpatterns = [
    path("tracking/positions/", PositionBatchView.as_view(), name="tracking-positions"),
    path("tracking/trucks/", TruckLatestView.as_view(), name="tracking-trucks"),
    path("tracking/simulate/", SimulateView.as_view(), name="tracking-simulate"),
]
