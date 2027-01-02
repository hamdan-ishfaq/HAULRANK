"""Copilot: LLM parses filters → deterministic engine → grounded narrate."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any

from apps.backhaul.engine import TripPair, best_chain_for_top_outbounds
from apps.scoring.engine import LoadInput, TruckInput, rank_loads
from integrations import llm_client
from integrations.figures import unknown_figures

logger = logging.getLogger("haulrank.copilot")

FILTER_KEYS = {"dest_region", "deadline", "min_net", "equipment", "prefer_backhaul"}

# Normalize common region names to seed dest_market codes
REGION_ALIASES = {
    "TEXAS": "TX",
    "TX": "TX",
    "OKLAHOMA": "OK",
    "OK": "OK",
    "TENNESSEE": "TN",
    "TN": "TN",
    "GEORGIA": "GA",
    "GA": "GA",
    "ILLINOIS": "IL",
    "IL": "IL",
    "ARIZONA": "AZ",
    "AZ": "AZ",
}

PARSE_SYSTEM = (
    "Extract load-search filters as JSON only. Keys allowed: "
    "dest_region (string), deadline (ISO date or null), min_net (number or null), "
    "equipment (dry_van|reefer|flatbed or null), prefer_backhaul (bool). "
    "No other keys. No prose."
)

NARRATE_SYSTEM = (
    "Tell a dispatcher which load to take and why, in at most three short sentences of plain text. "
    "Use ONLY the provided JSON and do not invent loads or numbers. Loads are listed best first. "
    "Talk about pay, money left after fuel and empty miles, in whole dollars and miles. "
    "Write loads as 'load 12'. No scores, markdown, symbols or technical words. "
    "If best_round_trip is given, recommend that pair: the load out, then the load back. "
    "If there are no loads, say that none match and suggest a lower minimum pay or another destination."
)

_LOAD_ID_RE = re.compile(
    r"\bload(?:\s*#?\s*|\s+id\s+)?(\d+)\b|#(\d{3,})",
    re.IGNORECASE,
)


def _normalize_filters(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in FILTER_KEYS:
        if key not in data or data[key] is None:
            continue
        val = data[key]
        if key == "min_net":
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError("min_net must be a number")
            out[key] = float(val)
        elif key == "prefer_backhaul":
            if not isinstance(val, bool):
                raise ValueError("prefer_backhaul must be a boolean")
            out[key] = val
        elif key == "equipment":
            if not isinstance(val, str):
                raise ValueError("equipment must be a string")
            out[key] = val
        elif key == "dest_region":
            if not isinstance(val, str):
                raise ValueError("dest_region must be a string")
            out[key] = val
        elif key == "deadline":
            out[key] = val
    return out


def parse_filters(message: str) -> dict[str, Any]:
    raw = llm_client.complete(PARSE_SYSTEM, message)
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise ValueError("Could not parse filters")
    data = json.loads(match.group())
    if not isinstance(data, dict):
        raise ValueError("Filters must be an object")
    unknown = set(data) - FILTER_KEYS
    if unknown:
        raise ValueError(f"Unknown filter keys: {sorted(unknown)}")
    return _normalize_filters(data)


def apply_filters(loads: list[LoadInput], filters: dict[str, Any]) -> list[LoadInput]:
    out = loads
    if eq := filters.get("equipment"):
        out = [l for l in out if l.equipment_type == eq]
    if region := filters.get("dest_region"):
        region_u = str(region).upper().strip()
        needle = REGION_ALIASES.get(region_u, region_u)
        out = [
            l
            for l in out
            if needle in l.dest_market.upper() or region_u in l.dest_market.upper()
        ]
    if "min_net" in filters:
        min_net = float(filters["min_net"])
        out = [l for l in out if l.rate_usd >= min_net]
    if filters.get("deadline"):
        try:
            deadline = datetime.fromisoformat(str(filters["deadline"]).replace("Z", "+00:00"))
            hours_left = max(
                1.0, (deadline - datetime.now(deadline.tzinfo)).total_seconds() / 3600
            )
            out = [l for l in out if l.est_transit_hours <= hours_left]
        except ValueError:
            pass
    return out


def _extract_load_ids(text: str) -> set[int]:
    found: set[int] = set()
    for m in _LOAD_ID_RE.finditer(text or ""):
        for g in m.groups():
            if g:
                found.add(int(g))
    return found


def trip_facts(pair: TripPair | None) -> dict[str, Any] | None:
    """A round trip with its own totals, for the answer and the model."""
    if pair is None:
        return None
    return {
        "outbound_id": pair.outbound_id,
        "return_id": pair.return_id,
        "combined_score": pair.combined_score,
        "pays_usd": pair.total_rate_usd,
        "left_after_fuel_usd": round(pair.combined_score * pair.total_hours, 2),
        "empty_miles": round(pair.total_deadhead_miles, 1),
    }


def _template_narration(engine_payload: dict[str, Any]) -> str:
    results = engine_payload.get("results") or []
    if not results:
        return "No loads matched the filters against the scoring engine."
    parts = []
    for row in results[:3]:
        if "left_after_fuel_usd" in row:
            parts.append(
                f"load {row['load_id']} pays ${row['pays_usd']:,.0f} and leaves ${row['left_after_fuel_usd']:,.0f} "
                f"after fuel, with {row['deadhead_miles']:.0f} empty miles"
            )
        else:
            parts.append(f"load {row['load_id']}")
    text = "Best loads first: " + "; ".join(parts) + "."
    pair = engine_payload.get("best_pair")
    if pair:
        text += (
            f" Best round trip: load {pair['outbound_id']} out and load {pair['return_id']} back. Together they pay "
            f"${pair['pays_usd']:,.0f} and leave ${pair['left_after_fuel_usd']:,.0f} after fuel, "
            f"with {pair['empty_miles']:.0f} empty miles."
        )
    return text


def ground_narration(
    narration: str, allowed: set[int], engine_payload: dict[str, Any], facts: Any
) -> str:
    """Keep the model's text only if its loads, dollars and miles are ones it was given."""
    invented = _extract_load_ids(narration) - allowed
    # Without loads the model may suggest a lower minimum pay, which is not a fact.
    figures = unknown_figures(narration, facts) if allowed else []
    if invented or figures:
        logger.warning("copilot narration replaced: loads %s, figures %s", sorted(invented), figures)
        return _template_narration(engine_payload)
    return narration


def _wants_tool_path(message: str) -> bool:
    """Route to tool loop for fleet-optimize intents (rank tools via run_copilot_tools / mocks)."""
    m = message.lower()
    return any(
        h in m
        for h in (
            "optimize",
            "whole fleet",
            "entire fleet",
            "assign all",
            "fleet assignment",
            "fleet-opt",
            "optimize_fleet",
        )
    )


def _allowed_from_tool_results(tool_results: list[dict[str, Any]]) -> set[int]:
    allowed: set[int] = set()
    for tr in tool_results:
        payload = tr.get("result") or {}
        for row in payload.get("results") or []:
            if "load_id" in row:
                allowed.add(int(row["load_id"]))
        pair = payload.get("best_pair") or {}
        for key in ("outbound_id", "return_id"):
            if pair.get(key) is not None:
                allowed.add(int(pair[key]))
        for row in payload.get("assignments") or []:
            if "load_id" in row:
                allowed.add(int(row["load_id"]))
        for row in payload.get("locked_assignments") or []:
            if "load_id" in row:
                allowed.add(int(row["load_id"]))
    return allowed


def run_copilot_tools(
    message: str,
    truck: TruckInput,
    loads: list[LoadInput],
    diesel: float,
    *,
    trucks: list[TruckInput] | None = None,
    locked_pairs: list[tuple[int, int]] | None = None,
) -> dict[str, Any]:
    """Tool-calling path over rank_loads / optimize_fleet engines."""
    from apps.copilot.tools import TOOL_SCHEMAS, TOOL_SYSTEM, make_tool_executor

    fleet = trucks or [truck]
    execute = make_tool_executor(
        truck=truck,
        trucks=fleet,
        loads=loads,
        diesel=diesel,
        locked_pairs=locked_pairs or [],
    )
    narration, tools_called, tool_results = llm_client.complete_with_tools(
        TOOL_SYSTEM,
        message,
        TOOL_SCHEMAS,
        execute,
    )
    engine_payload: dict[str, Any] = {
        "tools_called": tools_called,
        "tool_results": tool_results,
    }
    # Surface primary tool payload for UI compatibility
    filters: dict[str, Any] = {}
    results: list[dict[str, Any]] = []
    best_pair = None
    optimize_block = None
    for tr in tool_results:
        payload = tr.get("result") or {}
        if tr.get("name") == "rank_loads":
            filters = payload.get("filters") or {}
            results = payload.get("results") or []
            best_pair = payload.get("best_pair")
            engine_payload.update(
                {"filters": filters, "results": results, "best_pair": best_pair}
            )
        if tr.get("name") == "optimize_fleet":
            optimize_block = payload
            engine_payload["optimize"] = payload
            # Map assignments into results-shaped list for grounding template
            results = [
                {
                    "load_id": a["load_id"],
                    "overall": a.get("score", 0),
                    "rate_per_mile": 0.0,
                    "deadhead_miles": 0.0,
                }
                for a in (payload.get("assignments") or [])
            ]
            engine_payload["results"] = results

    allowed = _allowed_from_tool_results(tool_results)
    if not narration:
        narration = _template_narration(engine_payload)
    narration = ground_narration(narration, allowed, engine_payload, tool_results)
    return {
        "filters": filters,
        "results": results,
        "best_pair": best_pair,
        "narration": narration,
        "allowed_load_ids": sorted(allowed),
        "tools_called": tools_called,
        "optimize": optimize_block,
        "constraints_summary": (
            (optimize_block or {}).get("constraints_summary")
            or (
                (tool_results[0].get("result") or {}).get("constraints_summary")
                if tool_results
                else []
            )
            or []
        ),
    }


def run_copilot(
    message: str,
    truck: TruckInput,
    loads: list[LoadInput],
    diesel: float,
    *,
    trucks: list[TruckInput] | None = None,
    locked_pairs: list[tuple[int, int]] | None = None,
    force_tools: bool | None = None,
) -> dict[str, Any]:
    use_tools = force_tools if force_tools is not None else _wants_tool_path(message)
    if use_tools:
        try:
            return run_copilot_tools(
                message,
                truck,
                loads,
                diesel,
                trucks=trucks,
                locked_pairs=locked_pairs,
            )
        except RuntimeError:
            # Missing API key — fall through to classic path only if not forced
            if force_tools:
                raise

    # Loads on the road are only here for the fleet plan, which keeps them where they are.
    on_the_road = {load_id for _, load_id in locked_pairs or []}
    loads = [load for load in loads if load.id not in on_the_road]
    filters = parse_filters(message)
    filtered = apply_filters(loads, filters)
    ranked = rank_loads(truck, filtered, diesel)[:10]
    by_id = {load.id: load for load in filtered}
    pair = None
    if (
        filters.get("prefer_backhaul")
        or "backhaul" in message.lower()
        or "round" in message.lower()
    ):
        pair = best_chain_for_top_outbounds(truck, filtered, diesel)

    engine_payload = {
        "filters": filters,
        "results": [
            {
                "load_id": r.load_id,
                "overall": r.overall,
                "rate_per_mile": r.rate_per_mile,
                "deadhead_miles": r.deadhead_miles,
                "pays_usd": by_id[r.load_id].rate_usd,
                "left_after_fuel_usd": round(
                    by_id[r.load_id].rate_usd
                    - diesel / truck.mpg * (by_id[r.load_id].miles + r.deadhead_miles),
                    2,
                ),
            }
            for r in ranked
        ],
        "best_pair": trip_facts(pair),
    }
    # The model sees what it may talk about: the top loads in money, without internal scores.
    facts = {
        "minimum_pay_usd": filters.get("min_net"),
        "loads_found": len(ranked),
        "loads": [
            {
                "load": row["load_id"],
                "pays_usd": round(row["pays_usd"]),
                "left_after_fuel_usd": round(row["left_after_fuel_usd"]),
                "empty_miles": round(row["deadhead_miles"]),
            }
            for row in engine_payload["results"][:3]
        ],
    }
    if trip := engine_payload["best_pair"]:
        # Only the trip's own totals: a load's empty miles differ once it follows another load.
        facts = {
            "best_round_trip": {
                "load_out": trip["outbound_id"],
                "load_back": trip["return_id"],
                "together_pay_usd": round(trip["pays_usd"]),
                "together_left_after_fuel_usd": round(trip["left_after_fuel_usd"]),
                "together_empty_miles": round(trip["empty_miles"]),
            }
        }
    try:
        raw_narration = llm_client.complete(NARRATE_SYSTEM, json.dumps(facts))
    except Exception:
        # The ranking is done and does not need the model, so show it in our own words.
        logger.warning("copilot narration failed, using the template", exc_info=True)
        raw_narration = None
    allowed = {r.load_id for r in ranked}
    if pair:
        allowed.update({pair.outbound_id, pair.return_id})
    if raw_narration is None:
        narration = _template_narration(engine_payload)
    else:
        narration = ground_narration(raw_narration, allowed, engine_payload, facts)
    return {
        "filters": filters,
        "results": engine_payload["results"],
        "best_pair": engine_payload["best_pair"],
        "narration": narration,
        "allowed_load_ids": sorted(allowed),
        "tools_called": [],
    }
