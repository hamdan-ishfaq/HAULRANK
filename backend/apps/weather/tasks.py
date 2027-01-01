"""Background weather refresh. Runs only when a Celery worker consumes the queue."""

from __future__ import annotations

from integrations.openweather import assess_route

try:
    from celery import shared_task
except ImportError:  # pragma: no cover — celery optional until installed

    def shared_task(*_args, **_kwargs):
        def deco(fn):
            return fn

        return deco


@shared_task(name="apps.weather.tasks.refresh_route_weather")
def refresh_route_weather(origin_lat: float, origin_lon: float, dest_lat: float, dest_lon: float):
    # assess_route fills the shared cache itself (successful lookups only).
    assess_route(origin_lat, origin_lon, dest_lat, dest_lon)
