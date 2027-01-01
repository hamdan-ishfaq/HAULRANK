# "Where is my load?" over the Model Context Protocol

HaulRank can offer one read-only tool to a support inbox, such as
[NEXUS](https://github.com/hamdan-ishfaq/NEXUS), so that a broker or customer asking about
a load gets an answer from the carrier's own records. It is off by default.

## Turn it on

Set both on the API:

```bash
HAULRANK_MCP_TOKEN=<random, 16 characters or more>
HAULRANK_MCP_CARRIER=<username of the carrier account whose loads may be looked up>
```

For example `python -c "import secrets; print(secrets.token_urlsafe(32))"` for the token. The
endpoint is `/mcp` (streamable HTTP, `Authorization: Bearer <token>`). Without both settings it
answers 404.

## Connect to NEXUS

In NEXUS (API and worker), in `backend/.env`:

```bash
MCP_SERVERS='[{"business_id": "<your business id>", "name": "HaulRank", "url": "https://<your haulrank api>/mcp", "token": "<the same token>", "read": ["lookup_load_status"]}]'
```

NEXUS sends a token over plain `http` only with `ENVIRONMENT=development` or `test`.
`MCP_SERVERS` replaces NEXUS's sample shop for that business. If HaulRank is down or slow (a
free host that has gone to sleep takes a while to wake), NEXUS says the fact is unknown.

## Tracking codes

While the server is on, the Assignments page shows a code such as `HR-12-ABCDE23456` on each
accepted, dispatched or delivered load of that carrier. The dispatcher gives it to the customer,
who quotes it when asking.

The code is the load number plus an HMAC of the carrier and load ids, keyed with
`DJANGO_SECRET_KEY`. Nothing new is stored. Changing the secret key changes every code, and one
code cannot be withdrawn on its own.

## The tool

`lookup_load_status(tracking_code)` returns JSON under 2,000 characters:

| Field | Meaning |
|---|---|
| `status`, `status_meaning` | `accepted`, `dispatched` or `delivered` |
| `delivery_area` | the destination market, such as `TX` |
| `planned_pickup_from`, `planned_pickup_until` | the load's pickup window |
| `planned_delivery_by`, `planned_delivery_basis` | end of the window plus estimated driving hours; HaulRank stores no appointment time |
| `last_known_position` | only while dispatched: coordinates to one decimal (about 7 miles), straight-line miles to delivery to the nearest 5, time, age, and whether simulated |
| `looks_late`, `how_late_was_worked_out` | `yes`, `no` or `unknown`, and the rule used |
| `marked_delivered_at` | when someone marked it delivered |
| `demo_data` | present for the demo account: everything is made up |

`looks_late`:

- accepted: `yes` once the pickup window has closed with no dispatch recorded.
- dispatched: `yes` when the planned time has passed, or when even a straight line at 55 mph from
  the last position arrives after it. `no` needs a position from the last 5 minutes. Otherwise
  `unknown`. A `no` is optimistic: roads and rest stops are not counted.
- delivered: compares when it was marked delivered with the planned time.

## What is and is not checked

Checked:

- The bearer token, which identifies the calling program.
- The tracking code, which limits an answer to one load of the configured carrier.
- A wrong, malformed or unknown code, another carrier's load, and a load that is only offered all
  get the same answer, as an MCP error, so a caller does not count it as a confirmed look-up.
- 120 calls a minute with the right token, and 20 a minute with a wrong one, counted separately.
  If the cache is down the server answers 429.
- Requests with an `Origin` header (web pages) are refused.

Not checked:

- Who is asking. Anyone who has the code and reaches the inbox sees that load's status.
- Whether the truck has actually picked up the load. There is no pickup event, so `dispatched`
  covers driving to the pickup too.
- That the phone's position or clock is right.

Never returned: driver details, truck ids, pay rates, exact coordinates, origin coordinates. No
position is shown for a delivered load, from before this load was dispatched, or while the truck
is recorded on two dispatched loads.

There are no action tools: nothing a customer message asks for should change a dispatch record
without a person doing it in HaulRank.
