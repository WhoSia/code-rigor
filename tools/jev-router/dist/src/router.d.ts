import { type RouteOptions, type RoutingResult } from "./types.js";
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
export declare function routeCandidates(input: unknown, options?: RouteOptions): RoutingResult;
/** Short alias for {@link routeCandidates}. */
export declare const route: typeof routeCandidates;
