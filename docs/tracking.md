# Live truck tracking

Drivers' phones send their position. The dispatcher map asks for the newest
position of each truck every 10 seconds.

## How it works

- `POST /api/tracking/positions/` takes a batch of fixes (up to 500):
  `{"positions": [{"truck", "latitude", "longitude", "recorded_at"}]}`.
  `recorded_at` is the phone's clock. The server sets `received_at` itself.
  Offline phones send old fixes later, and that is fine.
- Each fix is stored only if all of these hold. Failures are listed in
  `rejected` with an index, and the rest of the batch is still stored.
  - the truck belongs to the caller (other users get "truck not found");
  - `recorded_at` is at most one minute in the future;
  - the truck has an `accepted` or `dispatched` assignment. An `offered`
    load does not count yet.
- Resending a batch is harmless. The unique `(truck, recorded_at)` pair
  drops duplicates without an error.
- Out-of-order fixes are stored as history, but they never become the
  "newest" one. Newest means the latest `recorded_at`, with `id` as the
  tie-breaker.
- `GET /api/tracking/trucks/` returns, for each of the caller's trucks, the
  newest fix and the active assignment. The assignment includes the
  straight-line distance to the destination, an ETA at 55 mph (the
  `AVG_SPEED_MPH` setting), and `suggest_delivered`. That flag is true only
  when the status is `dispatched`, the fix is at most five minutes old, and
  the truck is within 5 miles. It only suggests. A person confirms with the
  existing assignment status endpoint.
- The UI marks a fix older than five minutes as stale (grey, "last seen N
  minutes ago"). Fixes from the simulator carry `simulated: true` and are
  labelled "simulated".

A phone can never set `simulated`. Only the simulator writes it, either the
command above or `POST /api/tracking/simulate/` (`{"assignment", "progress"}`).
That endpoint exists for the public demo: it answers only the `demo` account,
only for its own dispatched loads, and places the truck on the line from pickup
to drop-off. The map's "Play the drive" button calls it.

## Demo simulator

```
cd backend
python manage.py simulate_positions --username demo --steps 20 --interval 15
```

It walks each truck that has an accepted or dispatched assignment from its
last known spot to the load's destination. The last fix is at the
destination. The command refuses to run when `DEBUG` is off unless you pass
`--force`, and it is not in the Celery beat schedule. Run it by hand.

## Retention

Positions older than 30 days (by `recorded_at`) are personal data and are
deleted:

- `python manage.py prune_positions`, or
- the Celery beat entry `prune-truck-positions-daily` (once a day), which
  runs only if a beat process is running (see `config/settings/base.py`).

## Polling or server-sent events

Polling is the right choice now. Ten seconds is fast enough for a dispatcher,
each request is short, and it works through the CORS setup we already have.

Move to server-sent events (SSE) when:

- dispatchers need updates within about one second, not ten;
- many dispatchers keep a map open, so polling load becomes the cost;
- the API runs on an async server (uvicorn or ASGI). Each open SSE
  connection holds a worker on the current gunicorn sync workers.

Things SSE makes harder in this setup:

- The browser `EventSource` cannot send an `Authorization` header. Putting the
  access token in the URL would leak it into logs, so the stream needs a
  cookie or a short-lived ticket. This ties in with the HttpOnly-cookie
  question for the refresh token.
- The frontend (Vercel) and the API (Render) are on different domains, so the
  stream needs credentialed CORS.
- Reverse proxies must not buffer the stream.

## PostgreSQL limits

At one fix every 15 seconds per truck:

- 1,000 trucks make about 5.8 million rows a day. Thirty days is about 173
  million rows, which is large but still manageable for one table with good
  indexes.
- Each new fix is one insert, and the batch endpoint writes many at once, so
  write load stays small up to thousands of trucks.
- Deleting old rows with `DELETE` leaves dead rows that autovacuum must clean
  up. At the volumes above, switch to range partitions by day: retention then
  becomes `DROP TABLE` on an old partition, with no bloat.
- The "newest per truck" lookup is expected to use the `(truck, recorded_at)`
  unique index, which is why no extra index was added. This was not measured
  with EXPLAIN on a large table.
- PostgreSQL alone is not enough when we need geographic queries such as
  "trucks within 250 miles of this load". That needs PostGIS (see
  Problem 5 in the interview notes). Computing straight-line distance per row
  in Python is fine for the current fleet sizes.
- At fleet sizes we have not measured (an estimate: around 100,000 trucks
  sending fixes), or when a live stream needs very high fan-out, move positions to a time-series store. Keep assignments and
  ownership in PostgreSQL.

## Tests

```
cd backend && python -m pytest apps/tracking        # needs PostgreSQL
cd frontend && npm test                             # polling and stale marking
```
