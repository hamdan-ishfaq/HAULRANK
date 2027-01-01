"""Without a Celery worker, missing weather is fetched in background threads."""

import threading
import time

import pytest
from django.core.cache import cache

from apps.weather import service

ROW = {"load_id": 1, "overall": 0.8, "origin_lat": 41.0, "origin_lon": -87.0, "dest_lat": 32.0, "dest_lon": -96.0}


@pytest.fixture(autouse=True)
def threads_on(settings):
    settings.WEATHER_REFRESH_ASYNC = False
    settings.WEATHER_REFRESH_THREADS = True
    cache.clear()


def _slots_free() -> int:
    return service._slots._value


def _wait(check):
    deadline = time.monotonic() + 3
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def test_ranking_does_not_wait_and_a_route_is_fetched_once(monkeypatch):
    release, calls = threading.Event(), []

    def slow_provider(*route):
        calls.append(route)
        release.wait(3)

    monkeypatch.setattr(service, "assess_route", slow_provider)
    free = _slots_free()
    started = time.monotonic()
    assert service.annotate_weather([ROW])[0]["weather_status"] == "pending"
    service.annotate_weather([ROW])
    assert time.monotonic() - started < 1
    release.set()
    _wait(lambda: _slots_free() == free)
    assert len(calls) == 1


def test_a_failing_provider_gives_its_slot_back(monkeypatch):
    def broken(*route):
        raise RuntimeError("provider down")

    monkeypatch.setattr(service, "assess_route", broken)
    free = _slots_free()
    service.annotate_weather([ROW])
    _wait(lambda: _slots_free() == free)
