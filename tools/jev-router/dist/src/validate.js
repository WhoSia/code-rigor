import { POLICY_VERSION } from "./constants.js";
import { AXIS_KEYS, CLAIM_AXIS_KEYS, P0_CONSTRAINTS, REGRET_LEVELS, } from "./types.js";
/** Validation or policy error; the CLI reports it on stderr and exits with code 2. */
export class JevRouterError extends Error {
    code;
    constructor(code, message) {
        super(message);
        this.name = "JevRouterError";
        this.code = code;
    }
}
export const DEFAULT_MAX_ACTIVE = 3;
export const DEFAULT_LOW = 0.2;
export const DEFAULT_HIGH = 0.4;
const FORBIDDEN_EXACT = new Set([
    "score",
    "weightedscore",
    "totalscore",
    "compositescore",
    "aggregatescore",
    "overallscore",
    "finalscore",
    "combinedscore",
    "weightedsum",
    "weightedaverage",
    "weightedavg",
]);
/** Lowercase and drop separators so that `total_score`, `totalScore` and `TOTALSCORE` match. */
export function normalizeKey(key) {
    return key.toLowerCase().replace(/[^a-z0-9]/g, "");
}
/**
 * True when a field name is a single (weighted) aggregate score.
 * `schemas/decision_ledger.schema.json` forbids these names; the router rejects them outright.
 */
export function isForbiddenScoreKey(key) {
    const k = normalizeKey(key);
    if (FORBIDDEN_EXACT.has(k))
        return true;
    if (k.endsWith("score"))
        return true;
    if (k.includes("weighted") && (k.includes("sum") || k.includes("avg") || k.includes("average")))
        return true;
    return false;
}
function findForbidden(value, path, hits) {
    if (Array.isArray(value)) {
        value.forEach((item, i) => findForbidden(item, `${path}[${i}]`, hits));
        return;
    }
    if (value !== null && typeof value === "object") {
        for (const [key, child] of Object.entries(value)) {
            const childPath = path === "" ? key : `${path}.${key}`;
            if (isForbiddenScoreKey(key))
                hits.push(childPath);
            findForbidden(child, childPath, hits);
        }
    }
}
function label(index, field) {
    return `candidate[${index}].${field}`;
}
function optionalText(value, where) {
    if (value === undefined || value === null)
        return null;
    if (typeof value !== "string") {
        throw new JevRouterError("INVALID_INPUT", `${where}: expected string or null, got ${JSON.stringify(value)}`);
    }
    const trimmed = value.trim();
    return trimmed === "" ? null : trimmed;
}
function pickAlias(canonical, alias, where) {
    const a = optionalText(canonical, where);
    const b = optionalText(alias, `${where} (alias)`);
    if (a !== null && b !== null && a !== b) {
        throw new JevRouterError("INVALID_INPUT", `${where}: canonical field and alias disagree`);
    }
    return a ?? b;
}
function score01(value, where) {
    if (value === null)
        return null;
    if (typeof value !== "number" || !Number.isFinite(value)) {
        throw new JevRouterError("INVALID_INPUT", `${where}: expected a number in [0,1] or null, got ${JSON.stringify(value)}`);
    }
    if (value < 0 || value > 1) {
        throw new JevRouterError("INVALID_INPUT", `${where}: ${value} is outside [0,1]`);
    }
    return value;
}
function axesObject(value, keys, where) {
    if (value === null || typeof value !== "object" || Array.isArray(value)) {
        throw new JevRouterError("INVALID_INPUT", `${where}: expected an object with keys ${keys.join(", ")}`);
    }
    const obj = value;
    for (const key of Object.keys(obj)) {
        if (!keys.includes(key)) {
            throw new JevRouterError("INVALID_INPUT", `${where}: unknown key ${JSON.stringify(key)} (allowed: ${keys.join(", ")})`);
        }
    }
    const out = {};
    for (const key of keys) {
        if (!(key in obj)) {
            throw new JevRouterError("INVALID_INPUT", `${where}: missing key ${key} (use null when not verified)`);
        }
        out[key] = score01(obj[key], `${where}.${key}`);
    }
    return out;
}
export function checkDate(value, where, code = "INVALID_INPUT") {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) {
        throw new JevRouterError(code, `${where}: expected YYYY-MM-DD, got ${JSON.stringify(value)}`);
    }
    const [year, month, day] = value.split("-").map(Number);
    const dt = new Date(Date.UTC(year, month - 1, day));
    if (dt.getUTCFullYear() !== year || dt.getUTCMonth() !== month - 1 || dt.getUTCDate() !== day) {
        throw new JevRouterError(code, `${where}: not a calendar date: ${value}`);
    }
    return value;
}
/** Validate and normalize one candidate object (alias resolution, null preservation). */
export function normalizeCandidate(raw, index) {
    if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
        throw new JevRouterError("INVALID_INPUT", `candidate[${index}]: expected an object`);
    }
    const obj = raw;
    const candidate = pickAlias(obj.candidate, obj.id, label(index, "candidate"));
    if (candidate === null) {
        throw new JevRouterError("INVALID_INPUT", `candidate[${index}]: a non-empty candidate (or id) is required`);
    }
    const p0Raw = obj.p0_constraint;
    if (typeof p0Raw !== "string" || !P0_CONSTRAINTS.includes(p0Raw)) {
        throw new JevRouterError("INVALID_INPUT", `${label(index, "p0_constraint")}: expected PASS, BLOCK or CHECK, got ${JSON.stringify(p0Raw)}`);
    }
    const p0 = p0Raw;
    const axesRaw = axesObject(obj.axes, AXIS_KEYS, label(index, "axes"));
    const axes = {
        S: axesRaw.S ?? null,
        U: axesRaw.U ?? null,
        F: axesRaw.F ?? null,
        I: axesRaw.I ?? null,
    };
    let claimAxes = { E: null, C: null, G: null, X: null, Q: null };
    if (obj.claim_axes !== undefined && obj.claim_axes !== null) {
        const claimRaw = axesObject(obj.claim_axes, CLAIM_AXIS_KEYS, label(index, "claim_axes"));
        claimAxes = {
            E: claimRaw.E ?? null,
            C: claimRaw.C ?? null,
            G: claimRaw.G ?? null,
            X: claimRaw.X ?? null,
            Q: claimRaw.Q ?? null,
        };
    }
    let inputMaxRegret = null;
    if (obj.max_regret !== undefined && obj.max_regret !== null) {
        if (typeof obj.max_regret !== "string" || !REGRET_LEVELS.includes(obj.max_regret)) {
            throw new JevRouterError("INVALID_INPUT", `${label(index, "max_regret")}: expected LOW, MED, HIGH or null, got ${JSON.stringify(obj.max_regret)}`);
        }
        inputMaxRegret = obj.max_regret;
    }
    const decidedOn = optionalText(obj.decided_on, label(index, "decided_on"));
    if (decidedOn !== null)
        checkDate(decidedOn, label(index, "decided_on"));
    const policyVersion = optionalText(obj.policy_version, label(index, "policy_version"));
    let costEstimate = null;
    if (typeof obj.cost_estimate === "number" || typeof obj.cost_estimate === "string") {
        costEstimate = obj.cost_estimate;
    }
    else if (obj.cost_estimate !== undefined && obj.cost_estimate !== null) {
        throw new JevRouterError("INVALID_INPUT", `${label(index, "cost_estimate")}: expected string, number or null`);
    }
    return {
        candidate,
        lab_area: optionalText(obj.lab_area, label(index, "lab_area")),
        p0_constraint: p0,
        axes,
        claim_axes: claimAxes,
        uncertainty_evidence: optionalText(obj.uncertainty_evidence, label(index, "uncertainty_evidence")),
        input_max_regret: inputMaxRegret,
        designer_opinion: pickAlias(obj.designer_opinion, obj.builder_note, label(index, "designer_opinion")),
        skeptical_attack: pickAlias(obj.skeptical_attack, obj.skeptic_attack, label(index, "skeptical_attack")),
        reproducibility_evidence: pickAlias(obj.reproducibility_evidence, obj.auditor_evidence, label(index, "reproducibility_evidence")),
        cost_estimate: costEstimate,
        decided_on: decidedOn,
        policy_version: policyVersion,
        notes: optionalText(obj.notes, label(index, "notes")),
    };
}
/**
 * Validate an input array of candidates.
 * Rejects any single weighted-sum score field anywhere in the input (non-compensable policy).
 */
export function validateCandidates(input) {
    if (!Array.isArray(input)) {
        throw new JevRouterError("INVALID_INPUT", "input must be a JSON array of candidate objects");
    }
    if (input.length === 0) {
        throw new JevRouterError("INVALID_INPUT", "input array is empty");
    }
    const hits = [];
    findForbidden(input, "", hits);
    if (hits.length > 0) {
        throw new JevRouterError("FORBIDDEN_SCORE_FIELD", `single weighted-sum score field(s) are not allowed: ${hits.join(", ")}. This router never collapses axes into one composite score; remove the field and pass the P0 constraint plus the 4 axes (S, U, F, I) instead.`);
    }
    const out = input.map((raw, i) => normalizeCandidate(raw, i));
    const seen = new Set();
    for (const c of out) {
        if (seen.has(c.candidate)) {
            throw new JevRouterError("INVALID_INPUT", `duplicate candidate id: ${c.candidate}`);
        }
        seen.add(c.candidate);
    }
    return out;
}
/** Validate CLI/programmatic options and fill defaults. */
export function resolveOptions(options = {}) {
    const maxActive = options.maxActive ?? DEFAULT_MAX_ACTIVE;
    const low = options.lowThreshold ?? DEFAULT_LOW;
    const high = options.highThreshold ?? DEFAULT_HIGH;
    if (!Number.isInteger(maxActive) || maxActive < 1) {
        throw new JevRouterError("INVALID_OPTIONS", `--max-active must be an integer >= 1, got ${String(maxActive)}`);
    }
    if (!Number.isFinite(low) || !Number.isFinite(high) || low <= 0 || high > 1 || low >= high) {
        throw new JevRouterError("INVALID_OPTIONS", `thresholds must satisfy 0 < low < high <= 1, got low=${low} high=${high}`);
    }
    let decidedOn = null;
    if (options.decidedOn !== undefined && options.decidedOn !== null) {
        decidedOn = checkDate(options.decidedOn, "--decided-on", "INVALID_OPTIONS");
    }
    let policyVersion = POLICY_VERSION;
    if (options.policyVersion !== undefined) {
        const trimmed = options.policyVersion.trim();
        if (trimmed === "") {
            throw new JevRouterError("INVALID_OPTIONS", "--policy-version must be a non-empty string");
        }
        policyVersion = trimmed;
    }
    return { low, high, maxActive, policyVersion, decidedOn };
}
