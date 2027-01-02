"""A dollar or mile figure the engine did not produce never reaches the dispatcher."""
from unittest.mock import patch

import pytest

from apps.copilot.service import run_copilot
from apps.copilot.tests.test_tools import _load, _truck
from integrations.figures import unknown_figures

FACTS = {"loads": [{"load": 12, "pays_usd": 2150, "left_after_fuel_usd": 1612.4, "empty_miles": 38.6}]}


@pytest.mark.parametrize("text", [
    "Take load 12: it pays $2,150 and leaves $1,612 after fuel, with 39 empty miles.",
    "Load 12 leaves 1,613 dollars after 38 miles empty.",
    "Load 12 pays about $2.1k.",
    "Take load 12 and call by 5 pm.",
    "",
])
def test_figures_from_the_engine_pass(text):
    assert unknown_figures(text, FACTS) == []


@pytest.mark.parametrize("text, wrong", [
    ("Load 12 pays $2,510.", "$2,510"),
    ("Load 12 leaves 1,700 dollars.", "1,700 dollars"),
    ("Load 12 has 83 empty miles.", "83 empty miles"),
    ("Load 12 pays $3k.", "$3k"),
    ("Load 12 is a 300-mile trip.", "300-mile"),
    ("Load 12 has 12 empty miles.", "12 empty miles"),   # a load number is not a distance
])
def test_other_figures_are_found(text, wrong):
    assert unknown_figures(text, FACTS) == [wrong]


def _ask(answer):
    with patch("apps.copilot.service.llm_client.complete", side_effect=["{}", answer]):
        return run_copilot("best load", _truck(), [_load(1)], 3.8)


def test_a_wrong_amount_is_replaced_by_the_engines_own_text():
    row = _ask("Take load 1.")["results"][0]
    good = f"Take load 1, it pays ${row['pays_usd']:,.0f}."
    assert _ask(good)["narration"] == good
    wrong = _ask(f"Take load 1, it pays ${row['pays_usd'] + 400:,.0f}.")["narration"]
    assert wrong.startswith("Best loads first: load 1 pays") and f"${row['pays_usd']:,.0f}" in wrong
