#!/usr/bin/env python3
"""Deprecated entry — redirects to the single system suite (`scripts/e2e.py`).

Kept so older docs/commands still work.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    # Default local UI when only API host is passed (legacy e2e_full habit)
    if len(sys.argv) == 2:
        sys.argv.append("http://127.0.0.1:5173")
    brutal = Path(__file__).resolve().parent / "e2e_brutal.py"
    ns = runpy.run_path(str(brutal))
    raise SystemExit(ns["main"]())
