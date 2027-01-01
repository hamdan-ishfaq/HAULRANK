"""Which company gets the key, and what happens when the free quota runs out."""

from unittest.mock import patch

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.assignments.models import Assignment
from apps.fleet.models import Truck
from integrations import llm_client


@pytest.fixture(autouse=True)
def _clean(settings):
    cache.clear()
    settings.GROQ_API_KEY = settings.OPENROUTER_API_KEY = ""
    yield
    cache.clear()  # the request counter must not reach other tests


@pytest.mark.parametrize(
    "groq, openrouter, url, key",
    [
        ("gsk_a", "", llm_client.GROQ_URL, "gsk_a"),
        ("gsk_a", "sk-or-b", llm_client.GROQ_URL, "gsk_a"),
        ("", "sk-or-b", llm_client.OPENROUTER_URL, "sk-or-b"),
        ("", "gsk_a", llm_client.GROQ_URL, "gsk_a"),  # saved under the older name
    ],
)
def test_a_key_only_goes_to_its_own_company(settings, groq, openrouter, url, key):
    settings.GROQ_API_KEY, settings.OPENROUTER_API_KEY = groq, openrouter
    assert llm_client.provider()[:2] == (url, key)


def test_no_key_is_an_error():
    with pytest.raises(RuntimeError, match="No language model key"):
        llm_client.provider()


def test_rate_limit_is_reported_as_busy(settings):
    settings.GROQ_API_KEY = "gsk_a"
    with patch.object(httpx.Client, "post", return_value=httpx.Response(429)):
        with pytest.raises(llm_client.ModelBusy):
            llm_client.complete("s", "u")


@pytest.fixture
def demo(db):
    call_command("seed_demo", verbosity=0)
    user = get_user_model().objects.get(username="demo")
    client = APIClient()
    client.force_authenticate(user)
    truck = Truck.objects.filter(carrier__owner=user).order_by("id").first()
    return lambda question: client.post("/api/copilot/", {"message": question, "truck_id": truck.id}, format="json")


FILTERS = '{"dest_region": "TX", "equipment": "dry_van", "min_net": 500}'


def test_ranking_is_shown_when_the_quota_runs_out_halfway(demo):
    with patch("apps.copilot.service.llm_client.complete", side_effect=[FILTERS, llm_client.ModelBusy("busy")]):
        answer = demo("dry van loads to Texas that pay at least $500")
    assert answer.status_code == 200
    best = answer.data["results"][0]
    assert f"load {best['load_id']} pays" in answer.data["narration"]
    assert best["left_after_fuel_usd"] < best["pays_usd"]


def test_busy_model_answers_503_and_says_when_to_retry(demo):
    with patch("apps.copilot.service.llm_client.complete", side_effect=llm_client.ModelBusy("The model is busy")):
        answer = demo("anything")
    assert (answer.status_code, answer.data["code"], answer["Retry-After"]) == (503, "copilot_busy", "60")


def test_taken_loads_are_not_suggested(demo):
    with patch("apps.copilot.service.llm_client.complete", side_effect=[FILTERS, "ok", FILTERS, "ok", FILTERS, "ok"]):
        first, second = [r["load_id"] for r in demo("x").data["results"]][:2]
        other = Truck.objects.order_by("-id").first()
        Assignment.objects.create(load_id=first, truck=other, status="dispatched")
        Assignment.objects.create(load_id=second, truck=other, status="delivered")
        ids = [r["load_id"] for r in demo("x").data["results"]]
    assert ids and not {first, second} & set(ids)


def test_long_questions_and_floods_are_refused(demo):
    assert demo("x" * 501).status_code == 400
    codes = [demo("x" * 501).status_code for _ in range(10)]
    assert codes[-1] == 429


def test_round_trip_uses_the_totals_of_the_trip(demo):
    with patch("apps.copilot.service.llm_client.complete", side_effect=["{}", llm_client.ModelBusy("busy")]) as model:
        answer = demo("best round trip from here")
    trip = answer.data["best_pair"]
    facts = model.call_args.args[1]
    assert f'"together_empty_miles": {round(trip["empty_miles"])}' in facts and '"loads"' not in facts
    assert f"load {trip['outbound_id']} out and load {trip['return_id']} back" in answer.data["narration"]


def test_round_trip_found_by_a_tool_can_be_told_without_the_model(demo):
    def rank_then_say_nothing(system, user, tools, execute):
        return "", ["rank_loads"], [{"name": "rank_loads", "result": execute("rank_loads", {"prefer_backhaul": True})}]

    with patch("apps.copilot.service.llm_client.complete_with_tools", side_effect=rank_then_say_nothing):
        answer = demo("best round trip for the whole fleet")
    assert answer.status_code == 200
    assert "Best round trip: load" in answer.data["narration"]
