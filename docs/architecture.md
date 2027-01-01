# Architecture

```
React (Vite, TanStack Query) → Django/DRF → Postgres
                      ↓
               Scoring engine (pure Python)
                      ↓
     Redis cache | Groq or OpenRouter explain/copilot | EIA diesel | Open-Meteo weather
```

Tier 2: backhaul (same engine + `$/hr` net pair), copilot (parse → engine → narrate), weather risk.

Tier 3: fleet Hungarian assignment, reliability gate, lane z-score, analytics summary.

Invariant: LLM never writes scores.

## Ranking at scale

Ranking reads only the loads the engine could score. Three rules are applied in SQL, in
`backend/apps/scoring/candidates.py`:

1. Equipment matches the truck.
2. The load is not taken (an assignment is accepted, dispatched or delivered).
3. The origin lies inside a latitude/longitude bounding box. Its radius is the HOS reach,
   `hos_hours_remaining * 55 mph`. The engine requires `deadhead_hours + transit <= hos`, and
   transit is never negative, so no load outside that radius can be feasible.

The exact distance and HOS checks stay in Python (`haversine_miles`, `is_feasible`). The box is
only a superset, so SQL never drops a load the engine would rank. A test checks this with random
points, including the dateline and the poles.

Why a bounding box and not PostGIS: the free hosted Postgres tiers and a plain local Postgres
must keep working, and PostGIS is not on all of them. A btree index on `(origin_lat, origin_lon)`
serves the box well enough. The box also needs two cases handled: longitude wraps at plus or
minus 180, which gives two boxes, and a circle that reaches a pole, which gives a full-longitude
box.

Why the limit is HOS and not 250 miles: the engine has no 250-mile rule. A truck with 11 hours can
deadhead about 600 miles on a short load, and the engine ranks it. A 250-mile SQL cut would drop
those loads and change the ranking. If the owner wants 250 miles as a product rule, it has to
be added to the engine and to `truck_candidates_qs` together.

Return legs (backhaul) are fetched in one query: open loads whose origin is within 75 miles of
any of the top five outbound drop-offs. The pair logic is unchanged and gets that pool as
`return_pool`.

Weather is never fetched during a ranking. `annotate_weather` reads the cache for the rows on
the returned page. Missing routes get `weather_status: "pending"`. When
`WEATHER_REFRESH_ASYNC=1` and a Celery worker runs, missing routes are refreshed in the
background (`apps/weather/tasks.py`), with one queued task per route per 5 minutes. Without a
worker (the free host), a few background threads of the API process do it
(`WEATHER_REFRESH_THREADS`, on in production), so the next ranking has the weather.

The response is paged: 50 rows by default (`limit`, max 200, and `offset`), in the engine's
stable order `(-overall, load_id)`. Ranks are global, so page two continues at 51. The cache
keeps the full ranked list, so later pages need no recomputation.

Writes are batched: all `ScoreBreakdown` rows of a run go in one `bulk_create`. The
rank path issues a fixed number of queries whatever the board size (a test enforces this).

Concurrency: gunicorn runs gthread workers (`backend/gunicorn.conf.py`). `WEB_CONCURRENCY`
sets the workers (default 2) and `GUNICORN_THREADS` the threads per worker (default 4).
Each thread holds at most one database connection (`CONN_MAX_AGE` is 0), so the peak is
workers times threads, which is 8 by default.

Numbers and the benchmark are in [performance.md](performance.md).

