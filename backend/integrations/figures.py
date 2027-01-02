"""Checks that the money and miles a model wrote are figures it was given."""

from __future__ import annotations

import re
from typing import Any

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_FIGURE_RE = re.compile(
    rf"\$\s*(?P<usd>{_NUMBER})\s*(?P<usd_k>k\b)?"
    rf"|(?P<amount>{_NUMBER})\s*(?P<amount_k>k\b)?[\s-]*(?:(?:US\s+)?dollars?|USD)\b"
    rf"|(?P<miles>{_NUMBER})\s*(?P<miles_k>k\b)?[\s-]*(?:[a-z]+\s+)?(?:miles?|mi)\b",
    re.IGNORECASE,
)


_NAMES = {"load", "load_out", "load_back", "load_id", "truck_id", "outbound_id", "return_id", "rank"}


def _numbers(facts: Any) -> set[float]:
    if isinstance(facts, bool):
        return set()
    if isinstance(facts, (int, float)):
        return {float(facts)}
    if isinstance(facts, dict):
        facts = [value for key, value in facts.items() if key not in _NAMES]
    if isinstance(facts, (list, tuple)):
        return {number for fact in facts for number in _numbers(fact)}
    return set()


def unknown_figures(text: str, facts: Any) -> list[str]:
    """
    Dollar and mile figures in the text that are not in the facts, allowing for rounding.
    It does not check that a figure is given to the right load.
    """
    known = _numbers(facts)
    unknown = []
    for match in _FIGURE_RE.finditer(text or ""):
        kind = next(name for name in ("usd", "amount", "miles") if match[name])
        written = match[kind].replace(",", "").rstrip(".")
        step = 10.0 ** -len(written.partition(".")[2])
        value, room = float(written), step * 0.999   # rounded up, down or to the nearest
        if match[f"{kind}_k"]:
            value, room = value * 1000, step * 500   # "$2.1k" has to be the nearest
        if not any(abs(number - value) <= room for number in known):
            unknown.append(match[0].strip())
    return unknown
