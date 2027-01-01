"""The MCP server: who may call it, what it tells, and what it keeps to itself."""

import asyncio
import json
from datetime import timedelta

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assignments.models import Assignment
from apps.customer_status import server
from apps.customer_status.lookup import tracking_code
from apps.fleet.models import Carrier, Driver, Truck
from apps.loads.models import Load
from apps.tracking.models import TruckPosition

TOKEN = "test-token-0123456789"


@pytest.fixture(autouse=True)
def mcp_on(settings):
    settings.HAULRANK_MCP_TOKEN = TOKEN
    settings.HAULRANK_MCP_CARRIER = "ours"
    cache.clear()


def _carrier(username):
    user = get_user_model().objects.create_user(username=username, password="x-pass-12345")
    carrier = Carrier.objects.create(name=username, owner=user)
    truck = Truck.objects.create(
        carrier=carrier, equipment_type="dry_van", current_lat=32.7, current_lon=-96.8
    )
    Driver.objects.create(
        truck=truck, hos_hours_remaining=11, home_base_lat=32.7, home_base_lon=-96.8
    )
    return carrier, truck


def _load(hours_to_window_end=2.0, transit=5.0):
    end = timezone.now() + timedelta(hours=hours_to_window_end)
    return Load.objects.create(
        origin_lat=32.7767, origin_lon=-96.797, dest_lat=29.7604, dest_lon=-95.3698,
        dest_market="TX", miles=240, rate_usd=1234.5, equipment_type="dry_van",
        pickup_window_start=end - timedelta(hours=4), pickup_window_end=end,
        est_transit_hours=transit,
    )


def _book(truck, load, status="dispatched", ago=timedelta(hours=1)):
    at = (timezone.now() - ago).isoformat()
    steps = ["offered", "accepted", "dispatched", "delivered"]
    history = [{"status": s, "at": at, "by": "ours"} for s in steps[: steps.index(status) + 1]]
    return Assignment.objects.create(
        load=load, truck=truck, status=status, status_history=history
    )


def _fix(truck, lat=31.23456, lon=-96.01234, ago=timedelta(minutes=2), simulated=False):
    TruckPosition.objects.create(
        truck=truck, latitude=lat, longitude=lon,
        recorded_at=timezone.now() - ago, simulated=simulated,
    )


def _post(client, method, params=None, token=TOKEN, **extra):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    if token:
        extra["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    return client.post("/mcp", json.dumps(body), content_type="application/json", **extra)


def _ask(client, code):
    response = _post(
        client, "tools/call",
        {"name": "lookup_load_status", "arguments": {"tracking_code": code}},
    )
    assert response.status_code == 200
    return response.json()["result"]


def _facts(client, carrier, load):
    result = _ask(client, tracking_code(carrier.id, load.id))
    assert not result["isError"], result
    text = result["content"][0]["text"]
    assert len(text) < 2000
    return json.loads(text)


# --- who may call ---------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("token,carrier", [("", "ours"), ("short", "ours"), (TOKEN, "")])
def test_off_unless_token_and_carrier_are_set(client, settings, token, carrier):
    settings.HAULRANK_MCP_TOKEN = token
    settings.HAULRANK_MCP_CARRIER = carrier
    assert _post(client, "tools/list").status_code == 404


@pytest.mark.django_db
def test_token_origin_and_method_are_checked(client):
    assert _post(client, "tools/list", token=None).status_code == 401
    assert _post(client, "tools/list", token="x" * 20).status_code == 401
    assert _post(client, "tools/list", HTTP_ORIGIN="https://evil.example").status_code == 403
    assert client.get("/mcp", HTTP_AUTHORIZATION=f"Bearer {TOKEN}").status_code == 405


@pytest.mark.django_db
def test_rate_limit_and_wrong_tokens_do_not_lock_out_the_caller(client, monkeypatch):
    monkeypatch.setattr(server, "PER_MINUTE", 3)
    monkeypatch.setattr(server, "BAD_TOKEN_PER_MINUTE", 2)
    wrong = [_post(client, "ping", token="x" * 20).status_code for _ in range(3)]
    assert wrong == [401, 401, 429]
    right = [_post(client, "ping").status_code for _ in range(4)]
    assert right == [200, 200, 200, 429]


@pytest.mark.django_db
def test_refuses_when_the_limit_cannot_be_counted(client, monkeypatch):
    monkeypatch.setattr(server.cache, "incr", lambda key: None)  # django-redis, Redis down
    assert _post(client, "ping").status_code == 429


# --- protocol -------------------------------------------------------------------


@pytest.mark.django_db
def test_protocol(client):
    init = _post(client, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    assert init["protocolVersion"] == "2025-06-18"
    assert init["capabilities"] == {"tools": {}}
    tools = _post(client, "tools/list").json()["result"]["tools"]
    assert [t["name"] for t in tools] == ["lookup_load_status"]
    assert tools[0]["annotations"]["readOnlyHint"] is True
    note = client.post(
        "/mcp/", json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
    )
    assert note.status_code == 202 and note.content == b""
    assert _post(client, "resources/list").json()["error"]["code"] == -32601
    assert _post(client, "tools/call", {"name": "cancel_load"}).json()["error"]["code"] == -32602


@pytest.mark.django_db
@pytest.mark.parametrize("body,status", [("{", 400), ("[]", 400), ("[" * 5000, 400), ("x" * 9000, 413)])
def test_bad_bodies(client, body, status):
    response = client.post(
        "/mcp", body, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {TOKEN}"
    )
    assert response.status_code == status


# --- one answer for every kind of "no" ------------------------------------------


@pytest.mark.django_db
def test_every_miss_looks_the_same(client):
    ours, truck = _carrier("ours")
    theirs, their_truck = _carrier("theirs")
    mine, other, offered, unbooked = _load(), _load(), _load(), _load()
    _book(truck, mine)
    _book(their_truck, other)
    _book(truck, offered, status="offered")
    good = tracking_code(ours.id, mine.id)
    misses = [
        "", "hello", str(mine.id), f"HR-{mine.id}", f"HR-{mine.id}-AAAAAAAAAA",
        good[:-1] + ("A" if good[-1] != "A" else "B"),
        "HR-999999-AAAAAAAAAA", "HR-²-AAAAAAAAAA", "HR-" + "9" * 30 + "-A",
        tracking_code(ours.id, 999999),  # right code, no such load
        tracking_code(ours.id, other.id),  # another carrier's load
        tracking_code(theirs.id, other.id),  # their own valid code
        tracking_code(ours.id, offered.id),  # offered, not accepted
        tracking_code(ours.id, unbooked.id),
    ]
    answers = [_ask(client, code) for code in misses]
    assert all(a == answers[0] for a in answers), answers
    assert answers[0]["isError"] is True
    for arguments in ({}, {"tracking_code": 7}, None):
        params = {"name": "lookup_load_status", "arguments": arguments}
        assert _post(client, "tools/call", params).json()["result"] == answers[0]
    assert not _ask(client, f"  {good.lower()} ")["isError"]  # as a person may type it


# --- what is told ---------------------------------------------------------------


@pytest.mark.django_db
def test_dispatched_load_tells_the_facts_and_nothing_more(client):
    ours, truck = _carrier("ours")
    load = _load()
    _book(truck, load)
    _fix(truck)
    facts = _facts(client, ours, load)
    assert facts["status"] == "dispatched"
    assert facts["looks_late"] == "no"
    assert facts["last_known_position"] == {
        "approx_latitude": 31.2,
        "approx_longitude": -96.0,
        "approx_miles_to_delivery_straight_line": facts["last_known_position"][
            "approx_miles_to_delivery_straight_line"
        ],
        "recorded_at": facts["last_known_position"]["recorded_at"],
        "age_minutes": 2,
        "simulated": False,
    }
    assert facts["last_known_position"]["approx_miles_to_delivery_straight_line"] % 5 == 0
    assert "demo_data" not in facts
    assert set(facts) == {
        "status", "status_meaning", "delivery_area", "planned_pickup_from",
        "planned_pickup_until", "planned_delivery_by", "planned_delivery_basis",
        "last_known_position", "looks_late", "how_late_was_worked_out", "checked_at",
    }
    text = json.dumps(facts)
    for secret in ("1234", "31.23456", "96.01234", "hos", "driver", "truck_id", "rate_usd"):
        assert secret not in text, secret


@pytest.mark.django_db
def test_position_from_before_dispatch_is_not_shown(client):
    ours, truck = _carrier("ours")
    load = _load()
    _book(truck, load, ago=timedelta(minutes=10))
    _fix(truck, ago=timedelta(minutes=30))  # on the job before this one
    facts = _facts(client, ours, load)
    assert facts["last_known_position"] is None
    assert facts["looks_late"] == "unknown"


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["accepted", "delivered"])
def test_no_position_unless_dispatched(client, status):
    ours, truck = _carrier("ours")
    load = _load()
    _book(truck, load, status=status)
    _fix(truck)
    facts = _facts(client, ours, load)
    assert facts["last_known_position"] is None
    assert facts["looks_late"] == "no"


@pytest.mark.django_db
def test_position_withheld_when_the_truck_is_on_two_loads(client):
    ours, truck = _carrier("ours")
    load = _load()
    _book(truck, load)
    _book(truck, _load())
    _fix(truck)
    facts = _facts(client, ours, load)
    assert facts["last_known_position"] is None
    assert "more than one load" in facts["position_note"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "status,window_end,transit,fix_ago,expected",
    [
        ("accepted", -1.0, 5.0, None, "yes"),  # window closed, not dispatched
        ("dispatched", -8.0, 5.0, None, "yes"),  # planned time passed
        ("dispatched", 0.5, 1.0, timedelta(minutes=2), "yes"),  # about 180 mi left, 1.5 h
        ("dispatched", 2.0, 5.0, timedelta(minutes=50), "unknown"),  # too old to say "no"
        ("delivered", -8.0, 5.0, None, "yes"),
    ],
)
def test_lateness(client, status, window_end, transit, fix_ago, expected):
    ours, truck = _carrier("ours")
    load = _load(window_end, transit)
    _book(truck, load, status=status, ago=timedelta(hours=1))
    if fix_ago:
        _fix(truck, ago=fix_ago)
    facts = _facts(client, ours, load)
    assert facts["looks_late"] == expected, facts["how_late_was_worked_out"]


@pytest.mark.django_db
def test_demo_data_and_simulated_positions_are_labelled(client, settings):
    settings.HAULRANK_MCP_CARRIER = settings.DEMO_USERNAME
    demo, truck = _carrier(settings.DEMO_USERNAME)
    load = _load()
    _book(truck, load)
    _fix(truck, simulated=True)
    facts = _facts(client, demo, load)
    assert "made up" in facts["demo_data"]
    assert facts["last_known_position"]["simulated"] is True


# --- the code reaches the dispatcher only while the server is on -----------------


@pytest.mark.django_db
def test_dispatcher_sees_the_code_only_when_on(settings):
    ours, truck = _carrier("ours")
    load = _load()
    _book(truck, load)
    api = APIClient()
    api.force_authenticate(ours.owner)
    assert api.get("/api/assignments/").data[0]["tracking_code"] == tracking_code(ours.id, load.id)
    settings.HAULRANK_MCP_TOKEN = ""
    assert api.get("/api/assignments/").data[0]["tracking_code"] is None


# --- the official client, over real HTTP ----------------------------------------


@pytest.mark.django_db(transaction=True)
def test_official_mcp_client(live_server):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    ours, truck = _carrier("ours")
    load = _load()
    _book(truck, load)
    code = tracking_code(ours.id, load.id)

    async def run():
        headers = {"Authorization": f"Bearer {TOKEN}"}
        async with httpx.AsyncClient(headers=headers, timeout=10) as http:
            async with streamable_http_client(f"{live_server.url}/mcp", http_client=http) as (r, w, _):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
                    found = await session.call_tool("lookup_load_status", {"tracking_code": code})
                    missed = await session.call_tool("lookup_load_status", {"tracking_code": "no"})
                    return tools, found, missed

    tools, found, missed = asyncio.run(run())
    assert [t.name for t in tools] == ["lookup_load_status"]
    assert not found.isError and json.loads(found.content[0].text)["status"] == "dispatched"
    assert missed.isError
