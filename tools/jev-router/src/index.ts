/**
 * jev-router public module surface.
 *
 * Zero runtime dependencies; deterministic; no network, clock or LLM calls.
 */

export * from "./types.js";
export { VERSION, POLICY_VERSION } from "./constants.js";
export {
  DEFAULT_HIGH,
  DEFAULT_LOW,
  DEFAULT_MAX_ACTIVE,
  JevRouterError,
  checkDate,
  isForbiddenScoreKey,
  normalizeCandidate,
  normalizeKey,
  resolveOptions,
  validateCandidates,
} from "./validate.js";
export type { ErrorCode, ResolvedOptions } from "./validate.js";
export { route, routeCandidates } from "./router.js";
export { formatCompact, formatJson } from "./format.js";
export { USAGE, runCli } from "./cli.js";
export type { CliIO } from "./cli.js";
