"""Grounded LLM explanations — narrate stored scores only."""

from __future__ import annotations

import json
import logging

from apps.scoring.engine import AVG_SPEED_MPH
from apps.scoring.models import ScoreBreakdown, ScoreRun
from integrations import llm_client
from integrations.figures import unknown_figures

logger = logging.getLogger("haulrank.explain")

SYSTEM = (
    "You explain trucking load scores. Use ONLY the JSON numbers given. "
    "Do not invent rates, miles, or scores. One short paragraph."
)


def grounded_fallback(payload: dict) -> str:
    """Deterministic narration from stored numbers — used when LLM times out/fails."""
    return (
        f"This load pays ${payload['rate_usd']:,.0f} for {payload['miles']:,.0f} miles to {payload['dest_market']}. "
        f"Diesel, including {payload['deadhead_miles']:,.0f} empty miles to the pickup, is about "
        f"${payload['fuel_cost_usd']:,.0f}, which leaves ${payload['rate_usd'] - payload['fuel_cost_usd']:,.0f}. "
        f"It needs about {payload['hours_needed']:.1f} driving hours. "
        f"Rank #{payload['rank']} for this truck, overall score {payload['overall']:.2f} out of 1."
    )


def explain_top_n(score_run: ScoreRun, n: int = 3, load_id: int | None = None) -> list[ScoreBreakdown]:
    qs = score_run.results.select_related("load", "score_run__truck")
    if load_id is not None:
        qs = qs.filter(load_id=load_id)
    else:
        qs = qs.order_by("rank")[:n]
    rows = list(qs)
    for row in rows:
        if row.explanation_text:
            continue
        payload = {
            "rank": row.rank,
            "overall": row.overall,
            "rate_per_mile": row.rate_per_mile,
            "rate_per_mile_score": row.rate_per_mile_score,
            "deadhead_miles": row.deadhead_miles,
            "deadhead_penalty": row.deadhead_penalty,
            "fuel_efficiency_score": row.fuel_efficiency_score,
            "hos_feasibility": row.hos_feasibility,
            "market_preference_score": row.market_preference_score,
            "dest_market": row.load.dest_market,
            "miles": row.load.miles,
            "rate_usd": row.load.rate_usd,
            "fuel_cost_usd": round(
                score_run.diesel_usd_per_gal / row.score_run.truck.mpg * (row.load.miles + row.deadhead_miles), 2
            ),
            "hours_needed": round(row.deadhead_miles / AVG_SPEED_MPH + row.load.est_transit_hours, 2),
        }
        try:
            text = llm_client.complete(SYSTEM, json.dumps(payload))
        except Exception as exc:  # noqa: BLE001 — never stall dispatch UI on LLM
            logger.warning("explain LLM fallback load=%s: %s", row.load_id, exc)
            # Shown now but not stored, so the next request asks the model again.
            row.explanation_text = grounded_fallback(payload)
            continue
        left = payload["rate_usd"] - payload["fuel_cost_usd"]
        if figures := unknown_figures(text, [payload, left]):
            logger.warning("explain text replaced load=%s: figures %s", row.load_id, figures)
            text = grounded_fallback(payload)
        row.explanation_text = text
        row.save(update_fields=["explanation_text"])
    return rows
