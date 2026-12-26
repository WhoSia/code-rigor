/**
 * Shared types for jev-router: a deterministic, zero-dependency candidate router.
 *
 * Axis scores are 0..1 ordinal judgements, never probabilities, and null means
 * "not verified yet". Null is preserved everywhere and is never substituted with 0.
 */
export declare const AXIS_KEYS: readonly ["S", "U", "F", "I"];
export type AxisKey = (typeof AXIS_KEYS)[number];
export declare const CLAIM_AXIS_KEYS: readonly ["E", "C", "G", "X", "Q"];
export type ClaimAxisKey = (typeof CLAIM_AXIS_KEYS)[number];
/** 0..1 ordinal judgement, or null when not yet verified. Never substituted with 0. */
export type Score01 = number | null;
export type P0Constraint = "PASS" | "BLOCK" | "CHECK";
export type Verdict = "EXECUTE" | "REVIEW" | "HOLD" | "DROP";
export type RegretLevel = "LOW" | "MED" | "HIGH";
export type Axes = Record<AxisKey, Score01>;
export type ClaimAxes = Record<ClaimAxisKey, Score01>;
export declare const P0_CONSTRAINTS: readonly P0Constraint[];
export declare const VERDICTS: readonly Verdict[];
export declare const REGRET_LEVELS: readonly RegretLevel[];
/**
 * Candidate input record. Canonical names follow schemas/decision_ledger.schema.json.
 * Accepted aliases: id -> candidate, builder_note -> designer_opinion,
 * skeptic_attack -> skeptical_attack, auditor_evidence -> reproducibility_evidence.
 */
export interface CandidateInput {
    candidate?: string;
    id?: string;
    lab_area?: string | null;
    p0_constraint?: P0Constraint;
    axes?: Partial<Axes> | null;
    claim_axes?: Partial<ClaimAxes> | null;
    uncertainty_evidence?: string | null;
    max_regret?: RegretLevel | null;
    designer_opinion?: string | null;
    builder_note?: string | null;
    skeptical_attack?: string | null;
    skeptic_attack?: string | null;
    reproducibility_evidence?: string | null;
    auditor_evidence?: string | null;
    cost_estimate?: string | number | null;
    decided_on?: string | null;
    policy_version?: string | null;
    notes?: string | null;
}
/** Normalized candidate after alias resolution and validation. */
export interface NormalizedCandidate {
    candidate: string;
    lab_area: string | null;
    p0_constraint: P0Constraint;
    axes: Axes;
    claim_axes: ClaimAxes;
    uncertainty_evidence: string | null;
    input_max_regret: RegretLevel | null;
    designer_opinion: string | null;
    skeptical_attack: string | null;
    reproducibility_evidence: string | null;
    cost_estimate: string | number | null;
    decided_on: string | null;
    policy_version: string | null;
    notes: string | null;
}
/** One ledger record; every key is defined in schemas/decision_ledger.schema.json. */
export interface LedgerRecord {
    candidate: string;
    lab_area: string | null;
    p0_constraint: P0Constraint;
    axes: Axes;
    claim_axes: ClaimAxes;
    uncertainty_evidence: string | null;
    pareto_non_dominated: boolean | null;
    max_regret: RegretLevel | null;
    designer_opinion: string | null;
    skeptical_attack: string | null;
    reproducibility_evidence: string | null;
    verdict: Verdict;
    decided_on: string | null;
    policy_version: string | null;
    notes: string | null;
}
export interface RouteThresholds {
    low: number;
    high: number;
    maxActive: number;
}
export interface CandidateTrace {
    candidate: string;
    p0_constraint: P0Constraint;
    /** 1-based minimax-regret rank among Pareto survivors with computable regret, else null. */
    rank: number | null;
    /** Computed max regret R in [0,1], or null when not computable (null axis / not a survivor). */
    regretValue: number | null;
    inputMaxRegret: RegretLevel | null;
    /** true: kept in the non-dominated set; false: dominated; null: removed at the P0 gate. */
    paretoNonDominated: boolean | null;
    dominatedBy: string[];
    axesComplete: boolean;
    missingAxes: AxisKey[];
    rolesComplete: boolean;
    missingRoles: string[];
    cappedByPruning: boolean;
    costEstimate: string | number | null;
    reasons: string[];
}
export interface RouteSummary {
    total: number;
    EXECUTE: number;
    REVIEW: number;
    HOLD: number;
    DROP: number;
}
export interface RoutingResult {
    tool: "jev-router";
    version: string;
    policyVersion: string;
    thresholds: RouteThresholds;
    summary: RouteSummary;
    records: LedgerRecord[];
    trace: CandidateTrace[];
}
export interface RouteOptions {
    /** Cap on how many candidates may leave as EXECUTE (Pruning-First). Default 3. */
    maxActive?: number;
    /** R below this is LOW. Default 0.20. */
    lowThreshold?: number;
    /** R at or above this is HIGH; between low and high is MED. Default 0.40. */
    highThreshold?: number;
    /** Contract version written into records that do not carry one. */
    policyVersion?: string;
    /** Confirmation date (YYYY-MM-DD) for records that do not carry one. */
    decidedOn?: string | null;
}
