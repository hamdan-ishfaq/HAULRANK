import { useSyncExternalStore } from "react";

// The first-run path. Each step names the real control (data-guide) and is
// completed by the real action, not by pressing "next".
export const STEPS = [
  { id: "rank", path: "/", page: "Loads", title: "Pick a truck", text: "Choose a truck, then press Rank loads." },
  { id: "compare", path: "/", page: "Loads", title: "See why one wins", text: "Press Compare to see load 1 against load 2 in money." },
  { id: "offer", path: "/", page: "Loads", title: "Offer it", text: "Press Offer this load. If it is already taken, offer another." },
  { id: "dispatch", path: "/assignments", page: "Assignments", title: "Send the truck", text: "The driver says yes: press Mark accepted, then Mark dispatched." },
  { id: "drive", path: "/map", page: "Map", title: "Watch it drive", text: "Press Play the drive. The positions are simulated." },
  { id: "deliver", path: "/map", page: "Map", title: "Close the job", text: "The truck has arrived: press Confirm delivered." },
] as const;

export type StepId = (typeof STEPS)[number]["id"];
export type GuideState = { step: number; closed: boolean; assignmentId?: number };

const KEY = "haulrank.guide";
const listeners = new Set<() => void>();
let cached: { raw: string | null; state: GuideState } | undefined;

export function readGuide(): GuideState {
  const raw = localStorage.getItem(KEY);
  if (!cached || cached.raw !== raw) {
    let state: GuideState = { step: 0, closed: false };
    try {
      if (raw) state = JSON.parse(raw) as GuideState;
    } catch {
      // a damaged value starts the guide again
    }
    cached = { raw, state };
  }
  return cached.state;
}

export function writeGuide(state: GuideState) {
  localStorage.setItem(KEY, JSON.stringify(state));
  listeners.forEach((f) => f());
}

export function subscribeGuide(f: () => void) {
  listeners.add(f);
  return () => void listeners.delete(f);
}

// The user did something. Move past that step if the guide had not yet.
export function completeStep(id: StepId, assignmentId?: number) {
  const state = readGuide();
  if (state.closed) return;
  // Steps after the offer follow the load offered in this run.
  if (assignmentId !== undefined && id !== "offer" && state.assignmentId !== undefined && assignmentId !== state.assignmentId) return;
  const index = STEPS.findIndex((s) => s.id === id);
  if (index < state.step) return;
  writeGuide({ ...state, step: index + 1, assignmentId: id === "offer" ? assignmentId : state.assignmentId });
}

export const useGuide = () => useSyncExternalStore(subscribeGuide, readGuide);

export const restartGuide = () => writeGuide({ step: 0, closed: false });
