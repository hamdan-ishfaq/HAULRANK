"""Benchmark ranking on a large synthetic board. Not part of the test suite.

Seeds --loads loads into the configured database (marked dest_market BENCH-TX),
then times two paths for random trucks:
  before: read every load, rank and pair in Python (the old full scan)
  after:  database prefilter (bounding box, equipment, not taken), then the same engine
Weather and per-row saves are left out of both paths; they are not ranking work.
Seeded loads are deleted at the end unless --keep is given.
"""

from __future__ import annotations

import platform
import random
import time
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from apps.backhaul.engine import best_chain_for_top_outbounds
from apps.loads.models import Load
from apps.scoring import candidates
from apps.scoring.engine import AVG_SPEED_MPH, TruckInput, rank_loads

BENCH_MARKET = "BENCH-TX"
LOCAL_HOSTS = ("", "localhost", "127.0.0.1", "::1")


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(pct / 100 * (len(ordered) - 1))))
    return ordered[idx]


class Command(BaseCommand):
    help = "Seed synthetic loads and time full-scan vs prefiltered ranking (p50/p95)."

    def add_arguments(self, parser):
        parser.add_argument("--loads", type=int, default=100_000)
        parser.add_argument("--runs", type=int, default=20, help="random trucks per path")
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--keep", action="store_true", help="keep seeded loads afterwards")
        parser.add_argument(
            "--force", action="store_true", help="allow a non-local database host"
        )

    def handle(self, *args, **opts):
        host = connection.settings_dict.get("HOST") or ""
        if host not in LOCAL_HOSTS and not opts["force"]:
            raise CommandError(f"refusing to seed non-local database host {host!r} (use --force)")
        rng = random.Random(opts["seed"])
        trucks = [self._random_truck(rng) for _ in range(opts["runs"])]
        try:
            self._seed(rng, opts["loads"])
            self._report(trucks, opts["loads"])
        finally:
            if not opts["keep"]:
                Load.objects.filter(dest_market=BENCH_MARKET).delete()
                self.stdout.write("seeded loads deleted (use --keep to retain)")

    def _random_truck(self, rng: random.Random) -> TruckInput:
        return TruckInput(
            id=0,
            equipment_type="dry_van",
            lat=rng.uniform(26, 48),
            lon=rng.uniform(-123, -68),
            mpg=6.5,
            hos_hours_remaining=rng.uniform(8, 11),
            preferred_markets=[],
            no_go_markets=[],
        )

    def _seed(self, rng: random.Random, total: int) -> None:
        Load.objects.filter(dest_market=BENCH_MARKET).delete()
        start = timezone.now()
        batch = []
        for _ in range(total):
            olat, olon = rng.uniform(26, 48), rng.uniform(-123, -68)
            miles = rng.uniform(50, 1200)
            batch.append(
                Load(
                    origin_lat=olat,
                    origin_lon=olon,
                    dest_lat=olat + rng.uniform(-8, 8),
                    dest_lon=olon + rng.uniform(-10, 10),
                    dest_market=BENCH_MARKET,
                    miles=miles,
                    rate_usd=miles * rng.uniform(1.5, 3.5),
                    equipment_type=rng.choice(["dry_van", "dry_van", "reefer", "flatbed"]),
                    pickup_window_start=start,
                    pickup_window_end=start + timedelta(hours=6),
                    est_transit_hours=miles / AVG_SPEED_MPH + 0.5,
                )
            )
            if len(batch) == 5000:
                Load.objects.bulk_create(batch)
                batch = []
        Load.objects.bulk_create(batch)
        self.stdout.write(f"seeded {total} loads")

    def _before(self, truck: TruckInput, diesel: float) -> tuple[int, int]:
        loads = [candidates.to_load_input(l) for l in Load.objects.all()]
        ranked = rank_loads(truck, loads, diesel)
        best_chain_for_top_outbounds(truck, loads, diesel)
        return len(loads), len(ranked)

    def _after(self, truck: TruckInput, diesel: float) -> tuple[int, int]:
        cands = candidates.truck_candidates(truck)
        ranked = rank_loads(truck, cands, diesel)
        by_id = {l.id: l for l in cands}
        pool = candidates.return_candidates(
            [by_id[r.load_id] for r in ranked[:5]], truck.equipment_type
        )
        best_chain_for_top_outbounds(truck, cands, diesel, return_pool=pool)
        return len(cands), len(ranked)

    def _time(self, fn, trucks, diesel):
        times, sizes = [], []
        for t in trucks:
            t0 = time.perf_counter()
            sizes.append(fn(t, diesel))
            times.append((time.perf_counter() - t0) * 1000)
        return times, sizes

    def _report(self, trucks, total):
        diesel = 3.80
        with connection.cursor() as cur:
            cur.execute("select version()")
            pg = cur.fetchone()[0].split(",")[0]
        self.stdout.write(
            f"machine: {platform.platform()} · cpus={platform.os.cpu_count()} · "
            f"date={timezone.now().date().isoformat()} · {pg} · loads={total} · runs={len(trucks)}"
        )
        before_t, before_s = self._time(self._before, trucks, diesel)
        after_t, after_s = self._time(self._after, trucks, diesel)
        self.stdout.write("path\tp50_ms\tp95_ms\tavg_candidates\tavg_ranked")
        for name, t, s in (("before_full_scan", before_t, before_s), ("after_prefilter", after_t, after_s)):
            avg_c = sum(x[0] for x in s) / len(s)
            avg_r = sum(x[1] for x in s) / len(s)
            self.stdout.write(
                f"{name}\t{_percentile(t, 50):.1f}\t{_percentile(t, 95):.1f}\t{avg_c:.0f}\t{avg_r:.0f}"
            )
        truck = trucks[0]
        plan = candidates.truck_candidates_qs(truck).explain()
        self.stdout.write("EXPLAIN for the candidate query (first truck):")
        self.stdout.write(plan)
        self.stdout.write(f"index used: {'load_origin_latlon_idx' in plan}")
        self.stdout.write(f"DATABASE host={connection.settings_dict.get('HOST') or 'local socket'} name={settings.DATABASES['default'].get('NAME')}")
