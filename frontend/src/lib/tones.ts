import type { Tone } from "../ui/StatusTag";

export const COMPLIANCE_TONE: Record<string, Tone> = {
  clear: "good",
  watch: "neutral",
  restricted: "dashed",
  suspended: "bad",
};
