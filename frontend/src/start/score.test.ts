/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { LOADS, MPG, PLACES, START } from "./sample";
import { rankSample } from "./score";
import type { SampleLoad, SampleTruck } from "./score";

type Case = {
  name: string;
  truck: SampleTruck;
  diesel: number;
  loads: SampleLoad[];
  expected: { id: number; score: number; emptyMiles: number }[];
};

// Written by the backend engine; test_sample_parity.py checks the same file.
const cases: Case[] = JSON.parse(
  readFileSync("../backend/apps/scoring/tests/fixtures/sample_ranking.json", "utf8"),
);

describe("start page formula matches the backend", () => {
  it.each(cases)("$name", ({ truck, diesel, loads, expected }) => {
    const ranked = rankSample(truck, loads, diesel).filter((r) => r.score !== null);
    expect(ranked.map((r) => r.load.id)).toEqual(expected.map((e) => e.id));
    ranked.forEach((r, i) => {
      expect(r.score).toBeCloseTo(expected[i].score, 9);
      expect(r.emptyMiles).toBeCloseTo(expected[i].emptyMiles, 6);
    });
  });

  it("starts on a case where the best load is not the one that pays most", () => {
    const rows = rankSample({ ...PLACES[START.place], mpg: MPG, hours: START.hours }, LOADS, START.diesel);
    const richest = [...LOADS].sort((a, b) => b.rate - a.rate)[0];
    expect(rows[0].load.id).not.toBe(richest.id);
    expect(rows[0].left).toBe(Math.max(...rows.map((r) => r.left)));
  });
});
