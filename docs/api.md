# API

| Endpoint | Method | Auth | Purpose |
|----------|--------|------|---------|
| `/api/health/` | GET | no | Liveness |
| `/api/auth/register/` | POST | no | Register |
| `/api/auth/token/` | POST | no | JWT obtain |
| `/api/auth/token/refresh/` | POST | no | JWT refresh (rotates the refresh token) |
| `/api/auth/logout/` | POST | no | Blacklist a refresh token |
| `/api/trucks/` | CRUD | yes | Fleet (+ driver reliability) |
| `/api/loads/` | CRUD | yes | Load board |
| `/api/rank/?truck_id=&limit=&offset=` | POST | yes | Rank loads, 50 per page (`limit` max 200); `total`, `next_offset`; `best_single`; optional `best_pair` |
| `/api/rank/{id}/explain/` | POST | yes | Top-3 grounded explain |
| `/api/assignments/` | GET/POST/PATCH | yes | Assignment chain |
| `/api/assignments/{id}/history/` | GET | yes | Audit trail |
| `/api/copilot/` | POST | yes | NL → filters/tools → engine → narrate (`tools_called` when optimize path) |
| `/mcp` | POST | MCP bearer token | `lookup_load_status`; 404 unless configured ([mcp.md](mcp.md)) |
| `/api/fleet/optimize/?solver=` | POST | yes | Multi-truck assignment (`mip` default, or `hungarian`) |
| `/api/analytics/summary/` | GET | yes | Fleet KPIs |
| `/api/tracking/simulate/` | POST | demo account only | `{assignment, progress 0..1}`: one simulated position on a dispatched load |

`POST /api/assignments/` returns 409 `{"detail": "This load was just taken", "code": "load_already_taken"}` when another dispatcher's offer won the same load at the same moment. A load that is already taken when the request starts gets 400 instead.

Rank pages: `results` holds `limit` rows from `offset`. Each row carries the load figures (`miles`, `rate_usd`, `dest_market`, `est_transit_hours`) as well as the score parts. `next_offset` is null on the last page. Rows carry `weather_status`: `clear`, `severe`, `unavailable`, or `pending` (weather not cached yet; never blocks the ranking).

`best_pair.combined_score` = net USD/hour. Returned only when it beats the top single on that same metric.

### Fleet optimize response

```json
{
  "solver": "mip",
  "objective_value": 2.41,
  "assignments": [{"truck_id": 1, "load_id": 10, "score": 0.8}],
  "constraints_summary": ["one load per truck", "..."],
  "baseline_comparison": {"hungarian_objective": 2.41, "matches": true, "reason": "..."},
  "locked_assignments": [{"truck_id": 1, "load_id": 10}]
}
```

See [FLEET_MIP.md](FLEET_MIP.md).
