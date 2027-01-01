// Status by words plus shape and weight, never colour alone.
export type Tone = "neutral" | "good" | "strong" | "bad" | "dashed";

export function StatusTag({ tone = "neutral", children, title }: { tone?: Tone; children: string; title?: string }) {
  return (
    <span className={`tag tag-${tone}`} title={title}>
      {children}
    </span>
  );
}
