"""Is the fleet plan better when scores share one scale? Fixed, seeded, made-up fleets.

    cd backend && python -m evals.fleet_plan            # prints, writes evals/fleet_plan.json

"old" rebuilds the earlier matrix (each truck's rank_loads scores, scaled inside that
truck's own choices). "new" is the code the API runs. Both use the same solver.
Dollars are an estimate: rate minus diesel for loaded and empty miles. The plan does
not maximise them; it maximises the weighted score, so they are an outside check.
"""

import json
import random
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from apps.fleet_opt.types import build_utility_matrix
from apps.scoring.engine import AVG_SPEED_MPH, LoadInput, TruckInput, is_feasible, rank_loads
from integrations.distance import haversine_miles

DIESEL = 3.80
SCENARIOS = 300
SIZES = ((5, 30), (10, 60), (20, 80))  # (trucks, loads), 100 scenarios each
EQUIPMENT = ("dry_van", "reefer", "flatbed")
CITIES = (  # lat, lon, market
    (32.78, -96.80, "TX"), (29.76, -95.37, "TX"), (35.47, -97.52, "OK"), (30.27, -97.74, "TX"),
    (35.15, -90.05, "TN"), (33.75, -84.39, "GA"), (41.88, -87.63, "IL"), (33.45, -112.07, "AZ"),
)


def scenario(seed: int):
    rng = random.Random(seed)
    n_trucks, n_loads = SIZES[seed % len(SIZES)]

    def near(city):
        return city[0] + rng.uniform(-0.8, 0.8), city[1] + rng.uniform(-0.8, 0.8)

    trucks = []
    for i in range(n_trucks):
        lat, lon = near(rng.choice(CITIES))
        trucks.append(TruckInput(
            id=i + 1, equipment_type=rng.choice(EQUIPMENT), lat=lat, lon=lon,
            mpg=rng.uniform(5.5, 7.5), hos_hours_remaining=rng.uniform(5, 14),
            preferred_markets=rng.sample(["TX", "OK", "TN", "GA"], 2),
            no_go_markets=rng.sample(["IL", "AZ"], rng.randint(0, 1)),
        ))
    loads = []
    for j in range(n_loads):
        a, b = rng.sample(CITIES, 2)
        (olat, olon), (dlat, dlon) = near(a), near(b)
        miles = haversine_miles(olat, olon, dlat, dlon) * 1.2  # road is longer than straight
        loads.append(LoadInput(
            id=j + 1, origin_lat=olat, origin_lon=olon, dest_lat=dlat, dest_lon=dlon,
            dest_market=b[2], miles=miles, rate_usd=miles * rng.uniform(1.6, 3.4),
            equipment_type=rng.choice(EQUIPMENT), est_transit_hours=miles / AVG_SPEED_MPH,
        ))
    return trucks, loads


def old_matrix(trucks, loads):
    U = np.full((len(trucks), len(loads)), np.nan)
    for i, t in enumerate(trucks):
        ranked = {r.load_id: r.overall for r in rank_loads(t, loads, DIESEL)}
        for j, load in enumerate(loads):
            U[i, j] = ranked.get(load.id, np.nan)
    return U


def solve(U):
    """Highest total over feasible pairs; leaving a truck idle is allowed."""
    value = np.nan_to_num(U, nan=0.0)
    rows, cols = linear_sum_assignment(value, maximize=True)
    return [(i, j) for i, j in zip(rows, cols) if not np.isnan(U[i, j]) and value[i, j] > 0]


def net_usd(t, load):
    empty = haversine_miles(t.lat, t.lon, load.origin_lat, load.origin_lon)
    return load.rate_usd - DIESEL / t.mpg * (load.miles + empty)


def nearest_first(trucks, loads):
    """Simple baseline: each truck in turn takes the closest pickup it can still do."""
    free, out = set(range(len(loads))), []
    for i, t in enumerate(trucks):
        options = [
            (haversine_miles(t.lat, t.lon, loads[j].origin_lat, loads[j].origin_lon), j)
            for j in free if is_feasible(t, loads[j])
        ]
        if options:
            j = min(options)[1]
            free.remove(j)
            out.append((i, j))
    return out


def metrics(plan, trucks, loads):
    empty = sum(
        haversine_miles(trucks[i].lat, trucks[i].lon, loads[j].origin_lat, loads[j].origin_lon)
        for i, j in plan
    )
    net = sum(net_usd(trucks[i], loads[j]) for i, j in plan)
    hours = sum(loads[j].miles for _, j in plan) / AVG_SPEED_MPH + empty / AVG_SPEED_MPH
    return {"net_usd": net, "trucks_used": len(plan), "empty_miles": empty,
            "net_per_hour": net / hours if hours else 0.0}


def run(seeds=range(SCENARIOS)):
    rows = {"nearest_first": [], "old": [], "new": [], "best_possible_net": []}
    changed = 0
    for seed in seeds:
        trucks, loads = scenario(seed)
        dollars = np.full((len(trucks), len(loads)), np.nan)
        for i, t in enumerate(trucks):
            for j, load in enumerate(loads):
                if is_feasible(t, load):
                    dollars[i, j] = net_usd(t, load)
        plans = {
            "nearest_first": nearest_first(trucks, loads),
            "old": solve(old_matrix(trucks, loads)),
            "new": solve(build_utility_matrix(trucks, loads, DIESEL)),
            "best_possible_net": solve(dollars),
        }
        changed += set(plans["old"]) != set(plans["new"])
        for name, plan in plans.items():
            rows[name].append(metrics(plan, trucks, loads))

    summary = {
        name: {k: round(float(np.mean([r[k] for r in found])), 2) for k in found[0]}
        for name, found in rows.items()
    }
    versus = {}
    for key, higher_is_better in (("net_usd", True), ("trucks_used", True),
                                  ("empty_miles", False), ("net_per_hour", True)):
        diff = [(n[key] - o[key]) * (1 if higher_is_better else -1)
                for n, o in zip(rows["new"], rows["old"])]
        versus[key] = {"new_better": sum(d > 1e-6 for d in diff),
                       "new_worse": sum(d < -1e-6 for d in diff),
                       "same": sum(abs(d) <= 1e-6 for d in diff)}
    gain = np.array([n["net_usd"] - o["net_usd"] for n, o in zip(rows["new"], rows["old"])])
    half = 1.96 * gain.std(ddof=1) / np.sqrt(len(gain))
    return {"scenarios": len(seeds), "first_seed": seeds[0], "sizes": SIZES, "diesel_usd_per_gal": DIESEL,
            "plans_that_changed": changed, "mean_per_scenario": summary,
            "new_against_old": versus,
            "net_usd_gain_per_plan": {
                "mean": round(float(gain.mean()), 2),
                "ci95": [round(float(gain.mean() - half), 2), round(float(gain.mean() + half), 2)],
                "worst": round(float(gain.min()), 2), "best": round(float(gain.max()), 2),
            }}


if __name__ == "__main__":
    # "confirmation" was added after the first 300 gave an interval that included
    # zero: 2,000 further seeds, same code, nothing changed in between.
    result = {"first_run": run(), "confirmation": run(range(SCENARIOS, SCENARIOS + 2000))}
    text = json.dumps(result, indent=1)
    Path(__file__).with_suffix(".json").write_text(text + "\n")
    print(text)
