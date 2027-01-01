import type { RankResult } from "../api/client";
import { scoreParts, scoreSummary } from "../lib/score";

// The whole score in one bar: a segment per factor, sized by points earned.
export function ScoreBar({ row }: { row: RankResult }) {
  return (
    <span className="scorebar" role="img" aria-label={scoreSummary(row)} title={scoreSummary(row)}>
      {scoreParts(row).parts.map((p) => (
        <i key={p.key} className={`part-${p.key}`} style={{ width: `${p.points}%` }} />
      ))}
    </span>
  );
}
