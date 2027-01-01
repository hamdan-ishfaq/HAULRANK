import type { RankResult } from "../api/client";

// Must match WEIGHTS in backend/apps/scoring/engine.py (score.test.ts checks it).
export const WEIGHTS = { rate: 0.3, deadhead: 0.25, fuel: 0.2, hos: 0.15, market: 0.1 };

export type ScorePart = { key: keyof typeof WEIGHTS; label: string; points: number; max: number };

// The score as the backend builds it: five weighted factors, each out of its
// weight, plus a small lane-price adjustment (whatever is left of `overall`).
export function scoreParts(row: RankResult): { parts: ScorePart[]; lane: number; total: number } {
  const values: [ScorePart["key"], string, number][] = [
    ["rate", "Pay", row.rate_per_mile_score],
    ["deadhead", "Empty miles", 1 - row.deadhead_penalty],
    ["fuel", "Fuel", row.fuel_efficiency_score],
    ["hos", "Hours", row.hos_feasibility],
    ["market", "Market", row.market_preference_score],
  ];
  const parts = values.map(([key, label, v]) => ({
    key,
    label,
    points: v * WEIGHTS[key] * 100,
    max: WEIGHTS[key] * 100,
  }));
  const total = row.overall * 100;
  return { parts, total, lane: total - parts.reduce((sum, p) => sum + p.points, 0) };
}

export function scoreSummary(row: RankResult): string {
  const { parts, lane, total } = scoreParts(row);
  const list = parts.map((p) => `${p.label} ${p.points.toFixed(0)} of ${p.max.toFixed(0)}`);
  if (Math.abs(lane) >= 0.05) list.push(`lane price ${lane > 0 ? "+" : ""}${lane.toFixed(1)}`);
  return `Score ${total.toFixed(1)}: ${list.join(", ")}`;
}
