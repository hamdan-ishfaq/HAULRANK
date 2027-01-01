/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { RankResult } from "../api/client";
import { WEIGHTS, scoreParts } from "./score";

const row = {
  rate_per_mile_score: 0.5,
  deadhead_penalty: 0.2,
  fuel_efficiency_score: 1,
  hos_feasibility: 1,
  market_preference_score: 0,
  overall: 0.72,
} as RankResult;

describe("score parts", () => {
  it("uses the same weights as the backend engine", () => {
    const engine = readFileSync("../backend/apps/scoring/engine.py", "utf8");
    const block = engine.match(/WEIGHTS = \{([^}]*)\}/)![1];
    const backend = Object.fromEntries(
      [...block.matchAll(/"(\w+)": ([\d.]+)/g)].map((m) => [m[1], Number(m[2])]),
    );
    expect(WEIGHTS).toEqual(backend);
  });

  it("adds up to the overall score, with the rest shown as lane price", () => {
    const { parts, lane, total } = scoreParts(row);
    expect(parts.map((p) => Math.round(p.points))).toEqual([15, 20, 20, 15, 0]);
    expect(lane).toBeCloseTo(2);
    expect(total).toBeCloseTo(72);
  });
});
