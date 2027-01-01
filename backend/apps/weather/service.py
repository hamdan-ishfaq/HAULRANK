"""Attach weather risk to ranked rows. Reads the cache only; never calls a provider.

A row whose route is not cached yet gets weather_status "pending". Missing
routes are refreshed outside the request: by a Celery task when
WEATHER_REFRESH_ASYNC is on (needs a worker), otherwise by a small thread pool
in this process when WEATHER_REFRESH_THREADS is on (the free host has no
worker). A ranking never waits for an outside service.
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.core.cache import cache

from integrations.openweather import WeatherRisk, assess_route, route_cache_key

logger = logging.getLogger("haulrank.weather")

PENDING_MARK_TTL = 300  # seconds before a missing route may be queued again
PENDING_REASON = "Weather not available yet"
MAX_THREAD_JOBS = 50  # one page of results; more is left for the next ranking

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="weather")
_slots = threading.BoundedSemaphore(MAX_THREAD_JOBS)


def _route(row: dict) -> tuple[float, float, float, float]:
    return row["origin_lat"], row["origin_lon"], row["dest_lat"], row["dest_lon"]


def _read_cache(keys: list[str]) -> dict:
    try:
        return cache.get_many(keys)
    except Exception as exc:
        logger.warning("weather cache read failed: %s", exc)
        return {}


def _run_in_thread(route: tuple[float, float, float, float]) -> None:
    try:
        assess_route(*route)  # fills the shared cache itself
    except Exception as exc:
        logger.warning("weather refresh failed: %s", exc)
    finally:
        _slots.release()


def _start(route: tuple[float, float, float, float]) -> None:
    if settings.WEATHER_REFRESH_ASYNC:
        from apps.weather.tasks import refresh_route_weather

        try:
            refresh_route_weather.apply_async(args=list(route), retry=False)
        except Exception as exc:
            logger.warning("weather refresh not queued: %s", exc)
        return
    try:
        _pool.submit(_run_in_thread, route)
    except RuntimeError:  # the process is shutting down
        _slots.release()


def _queue_refresh(routes: list[tuple[float, float, float, float]]) -> None:
    if not (settings.WEATHER_REFRESH_ASYNC or settings.WEATHER_REFRESH_THREADS):
        return
    for route in routes:
        if not settings.WEATHER_REFRESH_ASYNC and not _slots.acquire(blocking=False):
            return  # enough lookups are waiting already
        key = route_cache_key(*route)
        try:
            # cache.add is atomic: only the first request queues a given route.
            first = cache.add(f"wx-pending:{key}", 1, PENDING_MARK_TTL)
        except Exception as exc:
            logger.warning("weather refresh not queued for %s: %s", key, exc)
            first = False
        if first:
            _start(route)
        elif not settings.WEATHER_REFRESH_ASYNC:
            _slots.release()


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
