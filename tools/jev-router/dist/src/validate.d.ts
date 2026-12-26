import { type NormalizedCandidate, type RouteOptions, type RouteThresholds } from "./types.js";
export type ErrorCode = "FORBIDDEN_SCORE_FIELD" | "INVALID_INPUT" | "INVALID_OPTIONS";
/** Validation or policy error; the CLI reports it on stderr and exits with code 2. */
export declare class JevRouterError extends Error {
    readonly code: ErrorCode;
    constructor(code: ErrorCode, message: string);
}
export declare const DEFAULT_MAX_ACTIVE = 3;
export declare const DEFAULT_LOW = 0.2;
export declare const DEFAULT_HIGH = 0.4;
/** Lowercase and drop separators so that `total_score`, `totalScore` and `TOTALSCORE` match. */
export declare function normalizeKey(key: string): string;
/**
 * True when a field name is a single (weighted) aggregate score.
 * `schemas/decision_ledger.schema.json` forbids these names; the router rejects them outright.
 */
export declare function isForbiddenScoreKey(key: string): boolean;
export declare function checkDate(value: string, where: string, code?: ErrorCode): string;
/** Validate and normalize one candidate object (alias resolution, null preservation). */
export declare function normalizeCandidate(raw: unknown, index: number): NormalizedCandidate;
/**
 * Validate an input array of candidates.
 * Rejects any single weighted-sum score field anywhere in the input (non-compensable policy).
 */
export declare function validateCandidates(input: unknown): NormalizedCandidate[];
export interface ResolvedOptions extends RouteThresholds {
    policyVersion: string;
    decidedOn: string | null;
}
/** Validate CLI/programmatic options and fill defaults. */
export declare function resolveOptions(options?: RouteOptions): ResolvedOptions;
