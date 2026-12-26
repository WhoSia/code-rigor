import type { CandidateTrace, LedgerRecord, RoutingResult } from "./types.js";

/** Canonical JSON rendering (2-space indent, trailing newline). Deterministic key order. */
export function formatJson(result: RoutingResult): string {
  return `${JSON.stringify(result, null, 2)}\n`;
}

function fmtScore(v: number | null): string {
  return v === null ? "null" : v.toFixed(2);
}

function shortNote(trace: CandidateTrace, record: LedgerRecord, maxActive: number): string {
  if (record.p0_constraint === "BLOCK") return "P0=BLOCK";
  const parts: string[] = [];
  if (record.p0_constraint === "CHECK") parts.push("P0=CHECK");
  if (trace.dominatedBy.length > 0) parts.push(`dominated by ${trace.dominatedBy.join(",")}`);
  if (trace.paretoNonDominated === true && !trace.axesComplete) {
    parts.push(`axes null: ${trace.missingAxes.join(",")}`);
  }
  if (trace.paretoNonDominated === true && trace.axesComplete) parts.push(`R:${record.max_regret ?? "null"}`);
  if (trace.paretoNonDominated === true && record.p0_constraint === "PASS" && !trace.rolesComplete && record.verdict !== "EXECUTE") {
    parts.push(`roles missing: ${trace.missingRoles.join(",")}`);
  }
  if (trace.cappedByPruning) parts.push(`cap>${maxActive}`);
  if (parts.length === 0) parts.push("ok");
  return parts.join("; ");
}

/**
 * Compact fixed-width table: one row per candidate plus a summary line.
 * Null scores are printed as `null`, never as a zero.
 */
export function formatCompact(result: RoutingResult): string {
  const traceByCandidate = new Map(result.trace.map((t) => [t.candidate, t]));
  const header = ["candidate", "P0", "S", "U", "F", "I", "Pareto", "R", "Verdict", "Note"];
  const rows: string[][] = result.records.map((r) => {
    const t = traceByCandidate.get(r.candidate)!;
    const pareto = r.pareto_non_dominated === null ? "null" : r.pareto_non_dominated ? "yes" : "no";
    const regret = t.regretValue === null ? "null" : `${r.max_regret ?? "?"}(${t.regretValue.toFixed(3)})`;
    return [
      r.candidate,
      r.p0_constraint,
      fmtScore(r.axes.S),
      fmtScore(r.axes.U),
      fmtScore(r.axes.F),
      fmtScore(r.axes.I),
      pareto,
      regret,
      r.verdict,
      shortNote(t, r, result.thresholds.maxActive),
    ];
  });
  const widths = header.map((h, col) => Math.max(h.length, ...rows.map((row) => row[col]!.length)));
  const line = (cells: string[]): string => cells.map((cell, col) => cell.padEnd(widths[col]!)).join("  ").trimEnd();

  const lines: string[] = [];
  lines.push(`jev-router v${result.version} (policy ${result.policyVersion}; max-active ${result.thresholds.maxActive}; LOW < ${result.thresholds.low.toFixed(2)} <= MED < ${result.thresholds.high.toFixed(2)} <= HIGH)`);
  lines.push(line(header));
  lines.push(widths.map((w) => "-".repeat(w)).join("  "));
  for (const row of rows) lines.push(line(row));
  const s = result.summary;
  lines.push("");
  lines.push(`Summary: ${s.EXECUTE} EXECUTE, ${s.REVIEW} REVIEW, ${s.HOLD} HOLD, ${s.DROP} DROP (${s.total} candidate(s))`);
  return `${lines.join("\n")}\n`;
}
