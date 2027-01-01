"""Attach weather risk to ranked rows. Reads the cache only; never calls a provider.

A row whose route is not cached yet gets weather_status "pending". Missing
routes are refreshed by a Celery task when WEATHER_REFRESH_ASYNC is on (needs
a worker). Without a worker the row simply stays pending, so a ranking never
waits for an outside service.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.cache import cache

from integrations.openweather import WeatherRisk, route_cache_key

logger = logging.getLogger("haulrank.weather")

PENDING_MARK_TTL = 300  # seconds before a missing route may be queued again
PENDING_REASON = "Weather not available yet"


def _route(row: dict) -> tuple[float, float, float, float]:
    return row["origin_lat"], row["origin_lon"], row["dest_lat"], row["dest_lon"]


def _read_cache(keys: list[str]) -> dict:
    try:
        return cache.get_many(keys)
    except Exception as exc:
        logger.warning("weather cache read failed: %s", exc)
        return {}


def _queue_refresh(routes: list[tuple[float, float, float, float]]) -> None:
    if not getattr(settings, "WEATHER_REFRESH_ASYNC", False):
        return
    from apps.weather.tasks import refresh_route_weather

    for route in routes:
        key = route_cache_key(*route)
        try:
            # cache.add is atomic: only the first request queues a given route.
            if cache.add(f"wx-pending:{key}", 1, PENDING_MARK_TTL):
                refresh_route_weather.apply_async(args=list(route), retry=False)
        except Exception as exc:
            logger.warning("weather refresh not queued for %s: %s", key, exc)


def annotate_weather(rows: list[dict], *, demo_load_id: int | None = None) -> list[dict]:
    """rows need load_id, overall and origin/dest coordinates. Returns new dicts."""
    keys = {r["load_id"]: route_cache_key(*_route(r)) for r in rows if r["load_id"] != demo_load_id}
    cached = _read_cache(list(keys.values()))
    _queue_refresh([_route(r) for r in rows if r["load_id"] != demo_load_id and keys[r["load_id"]] not in cached])

    out = []
    for r in rows:
        overall = r["overall"]
        if demo_load_id is not None and r["load_id"] == demo_load_id:
            risk = WeatherRisk(True, "Demo: severe winter storm on corridor", 0.45, "severe")
        else:
            c = cached.get(keys[r["load_id"]])
            if c is None:
                risk = WeatherRisk(False, PENDING_REASON, 0.0, "pending")
            else:
                risk = WeatherRisk(
                    active=c["active"],
                    reason=c["reason"],
                    severity=c["severity"],
                    status=c.get("status", "severe" if c["active"] else "clear"),
                )
        adjusted = max(0.0, overall * (1.0 - risk.severity * 0.5)) if risk.active else overall
        out.append(
            {
                **r,
                "weather_risk": risk.active,
                "weather_status": risk.status,
                "weather_reason": risk.reason,
                "overall_adjusted": adjusted,
            }
        )
    return out
