# Scoring formula

```
overall =
    0.30 * rate_per_mile_score
  + 0.25 * deadhead_penalty_inverted
  + 0.20 * fuel_efficiency_score
  + 0.15 * hos_feasibility
  + 0.10 * market_preference_score
```

Each continuous factor is min-max normalized 0–1 within the current batch before weighting.

The batch differs by screen. Ranking for one truck scales over that truck's feasible loads. The fleet plan scales once over every feasible (truck, load) pair (`score_fleet`), because it adds scores across trucks; scaled per truck, a truck with a single poor option would score it 1.0. With one truck the two are identical.

**Fuel factor (`fuel_efficiency_score`):** fuel is charged for the empty miles too, and spread over the paid miles:

```
fuel_cost_per_mi   = diesel_usd_per_gal / truck.mpg          (0 if mpg <= 0)
net_per_paid_mi    = rate_per_mile - fuel_cost_per_mi * (1 + deadhead_miles / loaded_miles)
fuel_efficiency_score = min-max of net_per_paid_mi across the batch
```

Because the empty miles differ per load, a load with a long empty drive loses more when diesel gets expensive, so diesel price can change the order. Loads with `loaded_miles <= 0` are excluded before this step. The helper `net_per_paid_mile` also falls back to plain loaded-mile fuel if miles are zero or missing, so it never divides by zero.

**HOS:** infeasible when `deadhead_hours + est_transit_hours > hos_hours_remaining` (strict `>`). Equality is **included** as feasible — product decision, not a bug.

**Equipment** mismatch → excluded.

**Non-physical inputs:** `miles <= 0` or `rate_usd < 0` → excluded.

**Backhaul radius:** return origin must be `<= 75` mi from outbound dest. Floating-point construction of “exactly 75.0” can overshoot by ~1e-13 and be excluded; treat the boundary as approximate.

**Versioning:** `ENGINE_VERSION` in `backend/apps/scoring/engine.py` is part of the rank cache key. Bump it whenever the scoring math changes, so cached results from the old formula are not served. Stored score runs keep the numbers they were computed with.

Implementation: `backend/apps/scoring/engine.py`, `backend/apps/backhaul/engine.py`.
