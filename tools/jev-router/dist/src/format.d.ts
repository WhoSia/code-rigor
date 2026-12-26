import type { RoutingResult } from "./types.js";
/** Canonical JSON rendering (2-space indent, trailing newline). Deterministic key order. */
export declare function formatJson(result: RoutingResult): string;
/**
 * Compact fixed-width table: one row per candidate plus a summary line.
 * Null scores are printed as `null`, never as a zero.
 */
export declare function formatCompact(result: RoutingResult): string;
