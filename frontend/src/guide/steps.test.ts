import { beforeEach, describe, expect, it } from "vitest";
import { STEPS, completeStep, readGuide, restartGuide, writeGuide } from "./steps";

beforeEach(() => localStorage.clear());

describe("guided path", () => {
  it("moves on only when the step's action happens, never backwards", () => {
    expect(readGuide().step).toBe(0);
    completeStep("offer", 7);
    expect(readGuide()).toMatchObject({ step: 3, assignmentId: 7 });
    completeStep("rank");
    expect(readGuide().step).toBe(3);
  });

  it("ignores another load's progress and finishes on its own", () => {
    completeStep("offer", 7);
    completeStep("deliver", 99);
    expect(readGuide().step).toBe(3);
    completeStep("deliver", 7);
    expect(readGuide().step).toBe(STEPS.length);
  });

  it("stays closed until restarted", () => {
    writeGuide({ step: 1, closed: true });
    completeStep("compare");
    expect(readGuide().step).toBe(1);
    restartGuide();
    expect(readGuide()).toEqual({ step: 0, closed: false });
  });
});
