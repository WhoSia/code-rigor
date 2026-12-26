import { VERSION } from "./constants.js";
import {
  AXIS_KEYS,
  type AxisKey,
  type Axes,
  type CandidateTrace,
  type LedgerRecord,
  type NormalizedCandidate,
  type RegretLevel,
  type RouteOptions,
  type RouteSummary,
  type RoutingResult,
  type RouteThresholds,
  type Verdict,
} from "./types.js";
import { resolveOptions, validateCandidates } from "./validate.js";

/** Compare by UTF-16 code units so ordering is identical in every locale. */
function cmpName(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

function axesComplete(axes: Axes): boolean {
  return AXIS_KEYS.every((k) => axes[k] !== null);
}

function missingAxes(axes: Axes): AxisKey[] {
  return AXIS_KEYS.filter((k) => axes[k] === null);
}

/** Pareto dominance: A >= B on all four axes and A > B on at least one; both must be fully scored. */
function dominates(a: Axes, b: Axes): boolean {
  if (!axesComplete(a) || !axesComplete(b)) return false;
  let strictly = false;
  for (const key of AXIS_KEYS) {
    const av = a[key] as number;
    const bv = b[key] as number;
    if (av < bv) return false;
    if (av > bv) strictly = true;
  }
  return strictly;
}

function regretLevel(value: number, thresholds: RouteThresholds): RegretLevel {
  if (value < thresholds.low) return "LOW";
  if (value < thresholds.high) return "MED";
  return "HIGH";
}

function missingRoles(c: NormalizedCandidate): string[] {
  const missing: string[] = [];
  if (c.designer_opinion === null) missing.push("designer_opinion");
  if (c.skeptical_attack === null) missing.push("skeptical_attack");
  if (c.reproducibility_evidence === null) missing.push("reproducibility_evidence");
  return missing;
}

function regretReason(value: number, level: RegretLevel): string {
  return `Minimax regret R=${value.toFixed(3)} (${level})`;
}

const round6 = (x: number): number => Math.round(x * 1e6) / 1e6;

/**
 * Route candidates in the fixed M8 order:
 *   1. P0 non-compensable gate (BLOCK -> DROP, CHECK -> REVIEW locked)
 *   2. Pareto non-dominated set (null axes stay incomparable and preserved)
 *   3. Minimax regret over the non-dominated set (null axis -> null regret)
 *   4. Pruning-First cap on EXECUTE slots
 *   5. M37 three-role court (missing role evidence demotes EXECUTE -> REVIEW)
 *
 * Deterministic: no weights, no randomisation, no clock, no LLM tokens.
 */
export function routeCandidates(input: unknown, options: RouteOptions = {}): RoutingResult {
  const candidates = validateCandidates(input);
  const opts = resolveOptions(options);
  const n = candidates.length;

  // ---- Step 1: P0 non-compensable gate -----------------------------------------------
  const blocked = new Set<string>();
  const pool: NormalizedCandidate[] = [];
  for (const c of candidates) {
    if (c.p0_constraint === "BLOCK") blocked.add(c.candidate);
    else pool.push(c);
  }

  // ---- Step 2: Pareto non-dominated set among P0 survivors --------------------------
  const dominatedBy = new Map<string, string[]>();
  for (const c of pool) dominatedBy.set(c.candidate, []);
  for (const victim of pool) {
    for (const rival of pool) {
      if (rival.candidate === victim.candidate) continue;
      if (dominates(rival.axes, victim.axes)) dominatedBy.get(victim.candidate)!.push(rival.candidate);
    }
  }
  for (const list of dominatedBy.values()) list.sort(cmpName);
  const survivors = pool.filter((c) => dominatedBy.get(c.candidate)!.length === 0);
  const survivorNames = new Set(survivors.map((c) => c.candidate));

  // ---- Step 3: Minimax regret over the non-dominated set ----------------------------
  const axisMax = new Map<AxisKey, number>();
  for (const key of AXIS_KEYS) {
    let max: number | null = null;
    for (const c of survivors) {
      const v = c.axes[key];
      if (v !== null && (max === null || v > max)) max = v;
    }
    if (max !== null) axisMax.set(key, max);
  }

  const regret = new Map<string, number | null>();
  for (const c of survivors) {
    if (!axesComplete(c.axes)) {
      regret.set(c.candidate, null);
      continue;
    }
    let worst = 0;
    for (const key of AXIS_KEYS) {
      const top = axisMax.get(key);
      const v = c.axes[key] as number;
      const gap = top === undefined ? 0 : top - v;
      if (gap > worst) worst = gap;
    }
    regret.set(c.candidate, round6(worst));
  }

  const ranked = survivors
    .filter((c) => (regret.get(c.candidate) ?? null) !== null)
    .sort((a, b) => {
      const ra = regret.get(a.candidate) as number;
      const rb = regret.get(b.candidate) as number;
      if (ra !== rb) return ra - rb;
      return cmpName(a.candidate, b.candidate);
    });
  const ranks = new Map<string, number>();
  ranked.forEach((c, i) => ranks.set(c.candidate, i + 1));

  // ---- Step 4: base verdict per the ordered decision table --------------------------
  interface Outcome {
    verdict: Verdict;
    reasons: string[];
    maxRegret: RegretLevel | null;
    capped: boolean;
  }
  const outcomes = new Map<string, Outcome>();

  for (const c of candidates) {
    const reasons: string[] = [];
    let verdict: Verdict;
    let maxRegret: RegretLevel | null = null;

    if (c.p0_constraint === "BLOCK") {
      verdict = "DROP";
      reasons.push("P0=BLOCK: non-compensable constraint violated -> DROP");
    } else if (c.p0_constraint === "CHECK") {
      verdict = "REVIEW";
      reasons.push("P0=CHECK: one verification step required -> REVIEW (locked)");
      const dom = dominatedBy.get(c.candidate)!;
      if (dom.length > 0) {
        reasons.push(`Pareto: dominated by ${dom.join(", ")} (P0=CHECK stays REVIEW, not DROP)`);
      } else {
        const r = regret.get(c.candidate) ?? null;
        if (r !== null) {
          maxRegret = regretLevel(r, opts);
          reasons.push(regretReason(r, maxRegret));
        }
      }
    } else {
      const dom = dominatedBy.get(c.candidate)!;
      if (dom.length > 0) {
        verdict = "DROP";
        reasons.push(`Pareto: dominated by ${dom.join(", ")} -> DROP`);
      } else if (!axesComplete(c.axes)) {
        verdict = "REVIEW";
        reasons.push(
          `Pareto: kept in non-dominated set; axes null (${missingAxes(c.axes).join(", ")}) make domination checks indeterminate, max_regret null -> REVIEW`,
        );
      } else {
        const r = regret.get(c.candidate) as number;
        maxRegret = regretLevel(r, opts);
        reasons.push(regretReason(r, maxRegret));
        if (maxRegret === "HIGH") {
          verdict = "HOLD";
        } else if (maxRegret === "MED") {
          verdict = "REVIEW";
        } else {
          const missing = missingRoles(c);
          if (missing.length === 0) {
            verdict = "EXECUTE";
            reasons.push("M37: three-role court complete (designer, skeptic, auditor) -> EXECUTE");
          } else {
            verdict = "REVIEW";
            reasons.push(`M37: missing role evidence (${missing.join(", ")}) -> EXECUTE demoted to REVIEW`);
          }
        }
      }
    }

    if (c.p0_constraint === "PASS" && survivorNames.has(c.candidate) && maxRegret !== null && maxRegret !== "LOW") {
      const missing = missingRoles(c);
      if (missing.length > 0) reasons.push(`M37: role evidence missing (${missing.join(", ")})`);
    }

    outcomes.set(c.candidate, { verdict, reasons, maxRegret, capped: false });
  }

  // ---- Step 5: Pruning-First cap on EXECUTE slots -----------------------------------
  const executables = candidates
    .filter((c) => outcomes.get(c.candidate)!.verdict === "EXECUTE")
    .sort((a, b) => {
      const ra = regret.get(a.candidate) as number;
      const rb = regret.get(b.candidate) as number;
      if (ra !== rb) return ra - rb;
      return cmpName(a.candidate, b.candidate);
    });
  executables.forEach((c, i) => {
    if (i >= opts.maxActive) {
      const oc = outcomes.get(c.candidate)!;
      oc.verdict = "HOLD";
      oc.capped = true;
      oc.reasons.push(
        `Pruning-First cap: executable #${i + 1} of ${executables.length} exceeds --max-active ${opts.maxActive} (minimax rank ${ranks.get(c.candidate) ?? "?"}) -> HOLD, revisit next cycle`,
      );
    }
  });

  // ---- Output ordering: survivors by minimax regret, then null-axis survivors, -----
  // ---- dominated candidates, P0-blocked candidates ----------------------------------
  const groupOf = (c: NormalizedCandidate): number => {
    if (blocked.has(c.candidate)) return 3;
    if (dominatedBy.get(c.candidate)!.length > 0) return 2;
    return regret.get(c.candidate) === null ? 1 : 0;
  };
  const ordered = [...candidates].sort((a, b) => {
    const ga = groupOf(a);
    const gb = groupOf(b);
    if (ga !== gb) return ga - gb;
    if (ga === 0) {
      const ra = regret.get(a.candidate) as number;
      const rb = regret.get(b.candidate) as number;
      if (ra !== rb) return ra - rb;
    }
    return cmpName(a.candidate, b.candidate);
  });

  const summary: RouteSummary = { total: n, EXECUTE: 0, REVIEW: 0, HOLD: 0, DROP: 0 };
  const records: LedgerRecord[] = [];
  const trace: CandidateTrace[] = [];

  for (const c of ordered) {
    const oc = outcomes.get(c.candidate)!;
    summary[oc.verdict] += 1;
    const reasons = [...oc.reasons];
    if (c.input_max_regret !== null && c.input_max_regret !== oc.maxRegret) {
      reasons.push(`input max_regret=${c.input_max_regret} overridden by recomputed ${oc.maxRegret ?? "null"}`);
    }
    const paretoVal: boolean | null = blocked.has(c.candidate) ? null : dominatedBy.get(c.candidate)!.length === 0;
    const roleMissing = missingRoles(c);
    const note = c.notes === null ? reasons.join(" ; ") : `${c.notes} | ${reasons.join(" ; ")}`;

    records.push({
      candidate: c.candidate,
      lab_area: c.lab_area,
      p0_constraint: c.p0_constraint,
      axes: { S: c.axes.S, U: c.axes.U, F: c.axes.F, I: c.axes.I },
      claim_axes: { E: c.claim_axes.E, C: c.claim_axes.C, G: c.claim_axes.G, X: c.claim_axes.X, Q: c.claim_axes.Q },
      uncertainty_evidence: c.uncertainty_evidence,
      pareto_non_dominated: paretoVal,
      max_regret: oc.maxRegret,
      designer_opinion: c.designer_opinion,
      skeptical_attack: c.skeptical_attack,
      reproducibility_evidence: c.reproducibility_evidence,
      verdict: oc.verdict,
      decided_on: c.decided_on ?? opts.decidedOn,
      policy_version: c.policy_version ?? opts.policyVersion,
      notes: note,
    });
    trace.push({
      candidate: c.candidate,
      p0_constraint: c.p0_constraint,
      rank: ranks.get(c.candidate) ?? null,
      regretValue: regret.get(c.candidate) ?? null,
      inputMaxRegret: c.input_max_regret,
      paretoNonDominated: paretoVal,
      dominatedBy: blocked.has(c.candidate) ? [] : [...dominatedBy.get(c.candidate)!],
      axesComplete: axesComplete(c.axes),
      missingAxes: missingAxes(c.axes),
      rolesComplete: roleMissing.length === 0,
      missingRoles: roleMissing,
      cappedByPruning: oc.capped,
      costEstimate: c.cost_estimate,
      reasons,
    });
  }

  return {
    tool: "jev-router",
    version: VERSION,
    policyVersion: opts.policyVersion,
    thresholds: { low: opts.low, high: opts.high, maxActive: opts.maxActive },
    summary,
    records,
    trace,
  };
}

/** Short alias for {@link routeCandidates}. */
export const route = routeCandidates;
