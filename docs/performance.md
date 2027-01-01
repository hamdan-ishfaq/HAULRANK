# Ranking performance

Measured on the developer machine below, against a local PostgreSQL 18.7 database (not the hosted free tier, so expect slower numbers there).

- Machine: Linux 7.0 x86_64, 12 CPUs (`platform.platform()` as printed by the benchmark)
- Date: 2027-01-01
- Board: 100,000 synthetic loads across the continental US, 1/2 dry van, 1/4 reefer, 1/4 flatbed
- Trucks: random positions, HOS 8 to 11 hours, 6.5 mpg

## Core ranking, before and after (`manage.py bench_rank --loads 100000 --runs 20`)

| Path | p50 ms | p95 ms | Loads read | Loads ranked (avg) |
|------|-------:|-------:|-----------:|-------------------:|
| before: full scan (read all loads, rank, pair) | 1230.4 | 1340.2 | 100,000 | 710 |
| after: database prefilter, same engine | 132.3 | 169.7 | 8,669 | 710 |

Both paths rank the same loads. The "before" path reproduces the old read-everything
step. It leaves out the old weather calls and the row-by-row saves, which the old endpoint
also did. Those parts were not timed, so these numbers cover ranking work only.

## Endpoint, cold and warm (`POST /api/rank/`, 100,000 loads, 20 runs each)

| Case | p50 ms | p95 ms | Ranked | Rows returned |
|------|-------:|-------:|-------:|--------------:|
| cold (cache cleared before each request) | 352.8 | 417.4 | 1,473 | 50 |
| warm (cache hit, same truck) | 235.2 | 259.7 | 1,473 | 50 |

The warm path is still about 235 ms. It reruns the candidate query and the ranking,
because the cache key is built from the candidate set. It skips the score writes.
The old endpoint was not timed end to end, so there is no measured before/after for the
full request.

## Index

`EXPLAIN` for the candidate query, from the benchmark:

```
Index Scan using load_origin_latlon_idx on loads_load
  Index Cond: (origin_lat >= ...) AND (origin_lat <= ...) AND (origin_lon >= ...) AND (origin_lon <= ...)
  Filter: (NOT (ANY (id = (hashed SubPlan 1).col1))) AND (equipment_type = 'dry_van')
```

The taken-load check runs as a hashed subplan over the assignments table.

## How to reproduce

```sh
cd backend
python manage.py migrate
python manage.py bench_rank --loads 100000 --runs 20
```

The command seeds loads marked `BENCH-TX`, times both paths, prints the plan, and deletes the seeded loads. It refuses non-local database hosts unless `--force` is given. It is not run by the test suite.
