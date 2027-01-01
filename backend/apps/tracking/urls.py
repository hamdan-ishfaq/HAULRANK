from django.urls import path

from .views import PositionBatchView, TruckLatestView

urlpatterns = [
    path("tracking/positions/", PositionBatchView.as_view(), name="tracking-positions"),
    path("tracking/trucks/", TruckLatestView.as_view(), name="tracking-trucks"),
]
