"""The start page ranks its sample loads in the browser (frontend/src/start/score.ts).

Both sides are checked against these fixtures, so a formula change here fails
until the fixtures, and then the browser copy, are updated.
"""

import json
from pathlib import Path

import pytest

from apps.scoring.engine import LoadInput, TruckInput, rank_loads

CASES = json.loads((Path(__file__).parent / "fixtures" / "sample_ranking.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_engine_matches_shared_fixture(case):
    t = case["truck"]
    truck = TruckInput(1, "dry_van", t["lat"], t["lon"], t["mpg"], t["hours"], t["preferred"], t["noGo"])
    loads = [
        LoadInput(l["id"], l["originLat"], l["originLon"], 0, 0, l["market"], l["miles"], l["rate"], "dry_van", l["transitHours"])
        for l in case["loads"]
    ]
    got = rank_loads(truck, loads, case["diesel"])
    assert [r.load_id for r in got] == [e["id"] for e in case["expected"]]
    for r, e in zip(got, case["expected"]):
        assert r.overall == pytest.approx(e["score"])
        assert r.deadhead_miles == pytest.approx(e["emptyMiles"])
