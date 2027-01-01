// Server messages use trade and field names. Say them in ordinary words.
export function plain(text: string): string {
  return text
    .replace(/HOS violations_90d=(\d+) ≥ \d+/g, (_, n) => `${n} driving-hour violation${n === "1" ? "" : "s"} in 90 days`)
    .replace(/inspection_pass_rate=([\d.]+) < ([\d.]+)/g, (_, a, b) => `inspection pass rate ${Math.round(a * 100)}% (needs ${Math.round(b * 100)}%)`)
    .replace(/on_time_pct=([\d.]+) < ([\d.]+)/g, (_, a, b) => `on time ${Math.round(a * 100)}% (needs ${Math.round(b * 100)}%)`)
    .replace(/reliability_score=([\d.]+) < ([\d.]+)/g, (_, a, b) => `reliability ${Math.round(a * 100)}% (needs ${Math.round(b * 100)}%)`)
    .replace("exclude HOS-infeasible pairs (deadhead+transit > remaining HOS)", "never more driving than the driver has hours left")
    .replace("exclude equipment mismatch", "the trailer must suit the load")
    .replace("locked brownfield assignments fixed (committed accepted/dispatched)", "loads already accepted stay where they are")
    .replace(/\bHOS\b/g, "driving hours")
    .replace(/\bdeadhead\b/gi, "empty miles");
}
