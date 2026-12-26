/**
 * Shared types for jev-router: a deterministic, zero-dependency candidate router.
 *
 * Axis scores are 0..1 ordinal judgements, never probabilities, and null means
 * "not verified yet". Null is preserved everywhere and is never substituted with 0.
 */
export const AXIS_KEYS = ["S", "U", "F", "I"];
export const CLAIM_AXIS_KEYS = ["E", "C", "G", "X", "Q"];
export const P0_CONSTRAINTS = ["PASS", "BLOCK", "CHECK"];
export const VERDICTS = ["EXECUTE", "REVIEW", "HOLD", "DROP"];
export const REGRET_LEVELS = ["LOW", "MED", "HIGH"];
