import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { AXIS_KEYS, JevRouterError, POLICY_VERSION, VERSION, formatCompact, formatJson, isForbiddenScoreKey, route, routeCandidates, } from "../src/index.js";
const ROLES = {
    designer_opinion: "designer note",
    skeptical_attack: "skeptic attack",
    reproducibility_evidence: "auditor evidence",
};
function cand(overrides) {
    return { ...ROLES, ...overrides };
}
function axes(S, U, F, I) {
    return { S, U, F, I };
}
function recordOf(result, name) {
    const r = result.records.find((x) => x.candidate === name);
    assert.ok(r, `missing record ${name}`);
    return r;
}
function traceOf(result, name) {
    const t = result.trace.find((x) => x.candidate === name);
    assert.ok(t, `missing trace ${name}`);
    return t;
}
function findUp(rel) {
    let dir = dirname(fileURLToPath(import.meta.url));
    for (let depth = 0; depth < 8; depth++) {
        const candidate = join(dir, rel);
        if (existsSync(candidate))
            return candidate;
        dir = dirname(dir);
    }
    throw new Error(`not found walking up: ${rel}`);
}
// ----------------------------------------------------------------------------- worked example
test("worked example: PASS survivors route to EXECUTE, HOLD, DROP in fixed order", () => {
    const input = [
        cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.92, 0.85, 0.88, 0.75) }),
        cand({ candidate: "B", p0_constraint: "PASS", axes: axes(0.95, 0.6, 0.4, 0.9) }),
        cand({ candidate: "C", p0_constraint: "PASS", axes: axes(0.7, 0.6, 0.5, 0.5) }),
    ];
    const result = routeCandidates(input);
    assert.deepEqual(result.records.map((r) => r.candidate), ["A", "B", "C"]);
    assert.equal(recordOf(result, "A").verdict, "EXECUTE");
    assert.equal(recordOf(result, "A").max_regret, "LOW");
    assert.equal(recordOf(result, "A").pareto_non_dominated, true);
    assert.equal(traceOf(result, "A").regretValue, 0.15);
    assert.equal(traceOf(result, "A").rank, 1);
    assert.equal(recordOf(result, "B").verdict, "HOLD");
    assert.equal(recordOf(result, "B").max_regret, "HIGH");
    assert.equal(traceOf(result, "B").regretValue, 0.48);
    assert.equal(traceOf(result, "B").rank, 2);
    assert.equal(recordOf(result, "C").verdict, "DROP");
    assert.equal(recordOf(result, "C").pareto_non_dominated, false);
    assert.equal(recordOf(result, "C").max_regret, null);
    assert.deepEqual(traceOf(result, "C").dominatedBy, ["A"]);
    assert.equal(traceOf(result, "C").rank, null);
    assert.deepEqual(result.summary, { total: 3, EXECUTE: 1, REVIEW: 0, HOLD: 1, DROP: 1 });
    assert.equal(result.tool, "jev-router");
    assert.equal(result.version, VERSION);
    assert.equal(result.policyVersion, POLICY_VERSION);
    assert.equal(route, routeCandidates);
});
test("deterministic: identical input yields byte-identical JSON", () => {
    const input = [
        cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.92, 0.85, 0.88, 0.75) }),
        cand({ candidate: "B", p0_constraint: "PASS", axes: axes(0.95, 0.6, 0.4, 0.9) }),
    ];
    assert.equal(formatJson(routeCandidates(input)), formatJson(routeCandidates(input)));
});
// ----------------------------------------------------------------------------- forbidden score
test("forbidden single weighted-score fields are rejected (any name, any depth)", () => {
    const names = [
        "score",
        "weighted_score",
        "total_score",
        "composite_score",
        "aggregate_score",
        "overall_score",
        "final_score",
        "combined_score",
        "weighted_sum",
        "weighted_average",
        "weightedScore",
        "totalScore",
        "axesScore",
    ];
    for (const name of names) {
        assert.equal(isForbiddenScoreKey(name), true, `expected ${name} to be forbidden`);
        for (const nest of ["root", "nested"]) {
            const base = cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9) });
            const payload = (nest === "root" ? { ...base } : { ...base, metrics: {} });
            if (nest === "root")
                payload[name] = 0.87;
            else
                payload.metrics[name] = 0.87;
            assert.throws(() => routeCandidates([payload]), (err) => err instanceof JevRouterError && err.code === "FORBIDDEN_SCORE_FIELD" && err.message.includes(name), `expected ${name} (${nest}) to be rejected`);
        }
    }
});
test("legitimate fields are not mistaken for a weighted score", () => {
    for (const name of ["max_regret", "axes", "claim_axes", "cost_estimate", "uncertainty_evidence", "notes", "lab_area"]) {
        assert.equal(isForbiddenScoreKey(name), false, `${name} must be allowed`);
    }
    const result = routeCandidates([
        cand({
            candidate: "A",
            p0_constraint: "PASS",
            axes: axes(0.9, 0.9, 0.9, 0.9),
            max_regret: "LOW",
            cost_estimate: "2 days",
            claim_axes: { E: 0.8, C: null, G: null, X: null, Q: null },
        }),
    ]);
    assert.equal(recordOf(result, "A").verdict, "EXECUTE");
    assert.equal(traceOf(result, "A").costEstimate, "2 days");
    assert.deepEqual(recordOf(result, "A").claim_axes, { E: 0.8, C: null, G: null, X: null, Q: null });
});
// ----------------------------------------------------------------------------- null preservation
test("null axes are never coerced to zero: incomparable candidates stay non-dominated with null regret", () => {
    const result = routeCandidates([
        cand({ candidate: "X-null-S", p0_constraint: "PASS", axes: axes(null, 0.9, 0.9, 0.9) }),
        cand({ candidate: "Y-low-S", p0_constraint: "PASS", axes: axes(0.1, 0.9, 0.9, 0.9) }),
    ]);
    const x = recordOf(result, "X-null-S");
    const y = recordOf(result, "Y-low-S");
    // If null were treated as 0, Y (0.1 > 0) would dominate X. It must not.
    assert.equal(x.pareto_non_dominated, true);
    assert.deepEqual(traceOf(result, "X-null-S").dominatedBy, []);
    assert.equal(y.pareto_non_dominated, true);
    assert.deepEqual(traceOf(result, "Y-low-S").dominatedBy, []);
    assert.equal(traceOf(result, "X-null-S").axesComplete, false);
    assert.deepEqual(traceOf(result, "X-null-S").missingAxes, ["S"]);
    assert.equal(x.max_regret, null);
    assert.equal(traceOf(result, "X-null-S").regretValue, null);
    assert.equal(x.verdict, "REVIEW");
    assert.equal(x.axes.S, null);
    // Y has complete axes; its regret uses only known survivor values (S max is 0.1, not 0).
    assert.equal(traceOf(result, "Y-low-S").regretValue, 0);
    assert.equal(y.max_regret, "LOW");
    assert.equal(y.verdict, "EXECUTE");
});
test("a null axis blocks domination in both directions", () => {
    const result = routeCandidates([
        cand({ candidate: "full", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9) }),
        cand({ candidate: "partial", p0_constraint: "PASS", axes: axes(0.1, 0.1, 0.1, null) }),
    ]);
    assert.equal(recordOf(result, "full").pareto_non_dominated, true);
    assert.equal(recordOf(result, "partial").pareto_non_dominated, true);
    assert.equal(recordOf(result, "partial").verdict, "REVIEW");
    assert.equal(recordOf(result, "full").verdict, "EXECUTE");
});
// ----------------------------------------------------------------------------- P0 gate
test("P0 BLOCK is dropped before Pareto and does not set axis maxima", () => {
    const result = routeCandidates([
        cand({ candidate: "blocked", p0_constraint: "BLOCK", axes: axes(1, 0, 0, 0) }),
        cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.82) }),
        cand({ candidate: "B", p0_constraint: "PASS", axes: axes(0.82, 0.9, 0.9, 0.9) }),
    ], { lowThreshold: 0.1, highThreshold: 0.2 });
    const b = recordOf(result, "blocked");
    assert.equal(b.verdict, "DROP");
    assert.equal(b.pareto_non_dominated, null);
    assert.equal(b.max_regret, null);
    assert.equal(traceOf(result, "blocked").rank, null);
    assert.equal(traceOf(result, "blocked").regretValue, null);
    // If the blocked S=1.0 counted, both survivors would reach R>=0.10 (MED -> REVIEW).
    assert.equal(traceOf(result, "A").regretValue, 0.08);
    assert.equal(traceOf(result, "B").regretValue, 0.08);
    assert.equal(recordOf(result, "A").max_regret, "LOW");
    assert.equal(recordOf(result, "A").verdict, "EXECUTE");
    assert.equal(recordOf(result, "B").verdict, "EXECUTE");
});
test("P0 CHECK locks REVIEW even with the best axes, and dominated CHECK stays REVIEW", () => {
    const result = routeCandidates([
        cand({ candidate: "check-top", p0_constraint: "CHECK", axes: axes(1, 0.95, 0.95, 0.95) }),
        cand({ candidate: "pass-mid", p0_constraint: "PASS", axes: axes(0.95, 1, 0.96, 0.96) }),
        cand({ candidate: "check-dominated", p0_constraint: "CHECK", axes: axes(0.5, 0.5, 0.5, 0.5) }),
    ]);
    // check-top has the lowest regret (LOW) yet stays REVIEW: P0=CHECK is non-compensable.
    assert.equal(traceOf(result, "check-top").regretValue, 0.05);
    const top = recordOf(result, "check-top");
    assert.equal(top.verdict, "REVIEW");
    assert.equal(top.pareto_non_dominated, true);
    assert.equal(top.max_regret, "LOW");
    const dom = recordOf(result, "check-dominated");
    assert.equal(dom.verdict, "REVIEW");
    assert.equal(dom.pareto_non_dominated, false);
    assert.equal(dom.max_regret, null);
    assert.deepEqual(traceOf(result, "check-dominated").dominatedBy, ["check-top", "pass-mid"]);
    // CHECK candidates still shape the minimax axis maxima for PASS survivors (S max = 1.0).
    assert.equal(traceOf(result, "pass-mid").regretValue, 0.05);
    assert.equal(recordOf(result, "pass-mid").verdict, "EXECUTE");
});
// ----------------------------------------------------------------------------- Pareto
test("Pareto dominance requires all axes >= and one strict; equal vectors do not dominate", () => {
    const result = routeCandidates([
        cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9) }),
        cand({ candidate: "B", p0_constraint: "PASS", axes: axes(0.8, 0.9, 0.9, 0.9) }),
        cand({ candidate: "C", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9) }),
    ]);
    assert.equal(recordOf(result, "B").verdict, "DROP");
    assert.equal(recordOf(result, "B").pareto_non_dominated, false);
    assert.deepEqual(traceOf(result, "B").dominatedBy, ["A", "C"]);
    assert.equal(recordOf(result, "A").pareto_non_dominated, true);
    assert.equal(recordOf(result, "C").pareto_non_dominated, true);
    assert.equal(recordOf(result, "A").verdict, "EXECUTE");
    assert.equal(recordOf(result, "C").verdict, "EXECUTE");
});
// ----------------------------------------------------------------------------- minimax regret
const THRESHOLD_SET = [
    // four pillars: each leads on one axis (max 1.0), giving R = 0.20 exactly -> MED
    cand({ candidate: "A-S", p0_constraint: "PASS", axes: axes(1, 0.8, 0.8, 0.8) }),
    cand({ candidate: "B-U", p0_constraint: "PASS", axes: axes(0.8, 1, 0.8, 0.8) }),
    cand({ candidate: "C-F", p0_constraint: "PASS", axes: axes(0.8, 0.8, 1, 0.8) }),
    cand({ candidate: "D-I", p0_constraint: "PASS", axes: axes(0.8, 0.8, 0.8, 1) }),
    // low regret, non-dominated: R = 0.15 -> LOW
    cand({ candidate: "E-low", p0_constraint: "PASS", axes: axes(0.95, 0.85, 0.85, 0.85) }),
    // high regret, non-dominated: R = 0.40 -> HIGH
    cand({ candidate: "F-high", p0_constraint: "PASS", axes: axes(0.6, 0.9, 0.9, 0.9) }),
];
test("minimax regret thresholds: R<0.20 LOW, 0.20<=R<0.40 MED, R>=0.40 HIGH", () => {
    const result = routeCandidates(THRESHOLD_SET);
    for (const name of ["A-S", "B-U", "C-F", "D-I", "E-low", "F-high"]) {
        assert.equal(recordOf(result, name).pareto_non_dominated, true, `${name} must be non-dominated`);
    }
    assert.equal(traceOf(result, "E-low").regretValue, 0.15);
    assert.equal(recordOf(result, "E-low").max_regret, "LOW");
    assert.equal(recordOf(result, "E-low").verdict, "EXECUTE");
    assert.equal(traceOf(result, "E-low").rank, 1);
    for (const name of ["A-S", "B-U", "C-F", "D-I"]) {
        assert.equal(traceOf(result, name).regretValue, 0.2, `${name} R`);
        assert.equal(recordOf(result, name).max_regret, "MED", `${name} level`);
        assert.equal(recordOf(result, name).verdict, "REVIEW", `${name} verdict`);
    }
    assert.equal(traceOf(result, "F-high").regretValue, 0.4);
    assert.equal(recordOf(result, "F-high").max_regret, "HIGH");
    assert.equal(recordOf(result, "F-high").verdict, "HOLD");
    assert.equal(traceOf(result, "F-high").rank, 6);
    assert.deepEqual(result.records.map((r) => r.candidate), ["E-low", "A-S", "B-U", "C-F", "D-I", "F-high"]);
    assert.deepEqual(result.summary, { total: 6, EXECUTE: 1, REVIEW: 4, HOLD: 1, DROP: 0 });
});
test("regret thresholds are configurable", () => {
    const strict = routeCandidates(THRESHOLD_SET, { lowThreshold: 0.1, highThreshold: 0.15 });
    assert.equal(recordOf(strict, "E-low").max_regret, "HIGH");
    assert.equal(recordOf(strict, "E-low").verdict, "HOLD");
    assert.equal(recordOf(strict, "A-S").max_regret, "HIGH");
    assert.equal(recordOf(strict, "A-S").verdict, "HOLD");
    const lenient = routeCandidates(THRESHOLD_SET, { lowThreshold: 0.5, highThreshold: 0.8, maxActive: 6 });
    assert.equal(recordOf(lenient, "E-low").max_regret, "LOW");
    assert.equal(recordOf(lenient, "E-low").verdict, "EXECUTE");
    assert.equal(recordOf(lenient, "F-high").max_regret, "LOW");
    assert.equal(recordOf(lenient, "F-high").verdict, "EXECUTE");
    assert.deepEqual(lenient.thresholds, { low: 0.5, high: 0.8, maxActive: 6 });
    assert.throws(() => routeCandidates(THRESHOLD_SET, { lowThreshold: 0.5, highThreshold: 0.5 }), (err) => err instanceof JevRouterError && err.code === "INVALID_OPTIONS");
});
// ----------------------------------------------------------------------------- Pruning-First cap
const CAP_SET = [
    // pillars: each leads on one axis, R = 0.02
    cand({ candidate: "E1", p0_constraint: "PASS", axes: axes(1, 0.98, 0.98, 0.98) }),
    cand({ candidate: "E2", p0_constraint: "PASS", axes: axes(0.98, 1, 0.98, 0.98) }),
    cand({ candidate: "E3", p0_constraint: "PASS", axes: axes(0.98, 0.98, 1, 0.98) }),
    cand({ candidate: "E4", p0_constraint: "PASS", axes: axes(0.98, 0.98, 0.98, 1) }),
    // centre: R = 0.01, the lowest
    cand({ candidate: "E5", p0_constraint: "PASS", axes: axes(0.99, 0.99, 0.99, 0.99) }),
];
test("Pruning-First cap: EXECUTE slots beyond --max-active are parked as HOLD", () => {
    const capped = routeCandidates(CAP_SET); // default maxActive = 3
    assert.equal(capped.thresholds.maxActive, 3);
    assert.deepEqual(capped.records.map((r) => [r.candidate, r.verdict]), [
        ["E5", "EXECUTE"],
        ["E1", "EXECUTE"],
        ["E2", "EXECUTE"],
        ["E3", "HOLD"],
        ["E4", "HOLD"],
    ]);
    assert.equal(traceOf(capped, "E3").cappedByPruning, true);
    assert.equal(traceOf(capped, "E4").cappedByPruning, true);
    assert.equal(traceOf(capped, "E2").cappedByPruning, false);
    assert.ok(traceOf(capped, "E3").reasons.some((r) => r.includes("Pruning-First cap")));
    assert.equal(recordOf(capped, "E3").max_regret, "LOW");
    assert.deepEqual(capped.summary, { total: 5, EXECUTE: 3, REVIEW: 0, HOLD: 2, DROP: 0 });
    const tight = routeCandidates(CAP_SET, { maxActive: 1 });
    assert.deepEqual(tight.records.map((r) => [r.candidate, r.verdict]), [
        ["E5", "EXECUTE"],
        ["E1", "HOLD"],
        ["E2", "HOLD"],
        ["E3", "HOLD"],
        ["E4", "HOLD"],
    ]);
    assert.throws(() => routeCandidates(CAP_SET, { maxActive: 0 }), (err) => err instanceof JevRouterError && err.code === "INVALID_OPTIONS");
    assert.throws(() => routeCandidates(CAP_SET, { maxActive: 1.5 }), (err) => err instanceof JevRouterError && err.code === "INVALID_OPTIONS");
});
test("Pruning-First cap does not consume slots for REVIEW/HOLD/DROP candidates", () => {
    const result = routeCandidates([
        cand({ candidate: "rev", p0_constraint: "CHECK", axes: axes(1, 0.4, 0.98, 0.98) }),
        cand({ candidate: "high", p0_constraint: "PASS", axes: axes(0.99, 0.5, 0.98, 0.98) }),
        cand({ candidate: "ex1", p0_constraint: "PASS", axes: axes(0.98, 1, 0.98, 0.98) }),
        cand({ candidate: "ex2", p0_constraint: "PASS", axes: axes(0.98, 0.98, 1, 0.98) }),
        cand({ candidate: "ex3", p0_constraint: "PASS", axes: axes(0.98, 0.98, 0.98, 1) }),
        cand({ candidate: "ex4", p0_constraint: "PASS", axes: axes(0.985, 0.985, 0.985, 0.985) }),
    ], { maxActive: 3 });
    assert.equal(recordOf(result, "rev").verdict, "REVIEW");
    assert.equal(recordOf(result, "rev").max_regret, "HIGH");
    assert.equal(recordOf(result, "high").verdict, "HOLD");
    assert.equal(recordOf(result, "high").max_regret, "HIGH");
    assert.equal(recordOf(result, "ex4").verdict, "EXECUTE");
    assert.equal(recordOf(result, "ex1").verdict, "EXECUTE");
    assert.equal(recordOf(result, "ex2").verdict, "EXECUTE");
    assert.equal(recordOf(result, "ex3").verdict, "HOLD");
    assert.equal(traceOf(result, "ex3").cappedByPruning, true);
    assert.equal(traceOf(result, "ex4").cappedByPruning, false);
});
// ----------------------------------------------------------------------------- M37 court
test("M37: missing skeptical_attack, auditor_evidence or builder_note demotes EXECUTE to REVIEW", () => {
    for (const missing of ["skeptical_attack", "reproducibility_evidence", "designer_opinion"]) {
        const base = cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9) });
        const broken = { ...base };
        delete broken[missing];
        const result = routeCandidates([broken]);
        assert.equal(recordOf(result, "A").verdict, "REVIEW", `missing ${missing} must demote`);
        assert.equal(recordOf(result, "A").max_regret, "LOW");
        assert.deepEqual(traceOf(result, "A").missingRoles, [missing]);
        assert.equal(traceOf(result, "A").rolesComplete, false);
        assert.ok(traceOf(result, "A").reasons.some((r) => r.includes("M37")));
    }
});
test("M37: blank role strings count as missing; HIGH and MED keep their own verdicts", () => {
    const blank = routeCandidates([
        { candidate: "A", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9), designer_opinion: "ok", skeptical_attack: "   ", reproducibility_evidence: "ok" },
    ]);
    assert.equal(recordOf(blank, "A").verdict, "REVIEW");
    assert.deepEqual(traceOf(blank, "A").missingRoles, ["skeptical_attack"]);
    const high = routeCandidates([
        { candidate: "A", p0_constraint: "PASS", axes: axes(1, 0.9, 0.9, 0.9) },
        { candidate: "B", p0_constraint: "PASS", axes: axes(0.5, 1, 1, 1), designer_opinion: "d" },
    ]);
    assert.equal(recordOf(high, "B").verdict, "HOLD");
    assert.equal(recordOf(high, "B").max_regret, "HIGH");
    assert.ok(traceOf(high, "B").reasons.some((r) => r.includes("M37")));
});
test("M37: aliases (id, builder_note, skeptic_attack, auditor_evidence) map to the ledger fields", () => {
    const result = routeCandidates([
        {
            id: "alias-candidate",
            p0_constraint: "PASS",
            axes: axes(0.9, 0.9, 0.9, 0.9),
            builder_note: "build plan",
            skeptic_attack: "counterexample found",
            auditor_evidence: "commit abc, tests 5/5",
            cost_estimate: 3,
        },
    ]);
    const rec = recordOf(result, "alias-candidate");
    assert.equal(rec.verdict, "EXECUTE");
    assert.equal(rec.designer_opinion, "build plan");
    assert.equal(rec.skeptical_attack, "counterexample found");
    assert.equal(rec.reproducibility_evidence, "commit abc, tests 5/5");
    assert.equal(traceOf(result, "alias-candidate").costEstimate, 3);
});
test("conflicting canonical field and alias is rejected", () => {
    assert.throws(() => routeCandidates([
        { candidate: "A", id: "B", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9), builder_note: "one", designer_opinion: "two" },
    ]), (err) => err instanceof JevRouterError && err.code === "INVALID_INPUT");
});
// ----------------------------------------------------------------------------- input validation
test("input validation rejects malformed candidates", () => {
    const ok = cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9) });
    const bad = (payload) => {
        try {
            routeCandidates(payload);
            return false;
        }
        catch (err) {
            return err instanceof JevRouterError && err.code === "INVALID_INPUT";
        }
    };
    assert.equal(bad({}), true);
    assert.equal(bad([]), true);
    assert.equal(bad([{ ...ok, candidate: undefined }]), true);
    assert.equal(bad([ok, ok]), true);
    assert.equal(bad([{ ...ok, p0_constraint: "pass" }]), true);
    assert.equal(bad([{ ...ok, axes: { S: 0.5, U: 0.5, F: 0.5 } }]), true);
    assert.equal(bad([{ ...ok, axes: { S: 0.5, U: 0.5, F: 0.5, I: 0.5, Z: 0.5 } }]), true);
    assert.equal(bad([{ ...ok, axes: { S: 1.5, U: 0.5, F: 0.5, I: 0.5 } }]), true);
    assert.equal(bad([{ ...ok, axes: { S: -0.1, U: 0.5, F: 0.5, I: 0.5 } }]), true);
    assert.equal(bad([{ ...ok, axes: { S: "0.5", U: 0.5, F: 0.5, I: 0.5 } }]), true);
    assert.equal(bad([{ ...ok, decided_on: "2026-2-3" }]), true);
    assert.equal(bad([{ ...ok, decided_on: "2026-02-30" }]), true);
    assert.equal(bad([{ ...ok, max_regret: "VERY_HIGH" }]), true);
    assert.equal(bad([{ ...ok, claim_axes: { E: 0.5 } }]), true);
    for (const key of AXIS_KEYS) {
        assert.equal(bad([{ ...ok, axes: { S: 0.5, U: 0.5, F: 0.5, I: 0.5, [key]: Number.NaN } }]), true);
    }
});
test("input max_regret is recomputed; a disagreement is recorded in notes", () => {
    const result = routeCandidates([
        cand({ candidate: "P", p0_constraint: "PASS", axes: axes(1, 0.9, 0.9, 0.9) }),
        cand({ candidate: "Q", p0_constraint: "PASS", axes: axes(0.5, 1, 1, 1), max_regret: "LOW" }),
    ]);
    const q = recordOf(result, "Q");
    assert.equal(q.max_regret, "HIGH");
    assert.ok(q.notes?.includes("input max_regret=LOW overridden by recomputed HIGH"));
    assert.equal(traceOf(result, "Q").inputMaxRegret, "LOW");
});
test("decided_on / policy_version defaults and overrides", () => {
    const result = routeCandidates([
        cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.9, 0.9, 0.9, 0.9), decided_on: "2026-12-01" }),
        cand({ candidate: "B", p0_constraint: "PASS", axes: axes(0.8, 0.9, 0.9, 0.9) }),
    ], { decidedOn: "2026-12-26", policyVersion: "2026-12-26.1" });
    assert.equal(recordOf(result, "A").decided_on, "2026-12-01");
    assert.equal(recordOf(result, "B").decided_on, "2026-12-26");
    assert.equal(recordOf(result, "A").policy_version, "2026-12-26.1");
    assert.equal(recordOf(result, "B").policy_version, "2026-12-26.1");
});
// ----------------------------------------------------------------------------- schema + formats
test("records conform to schemas/decision_ledger.schema.json (keys, enums, forbidden fields)", () => {
    const schemaPath = findUp("schemas/decision_ledger.schema.json");
    const schema = JSON.parse(readFileSync(schemaPath, "utf-8"));
    const allowed = new Set(Object.keys(schema.properties));
    const required = schema.required;
    const forbidden = new Set(schema["x-forbidden-fields"]);
    const result = routeCandidates([
        cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.92, 0.85, 0.88, 0.75), lab_area: "Lab-A", uncertainty_evidence: "[0.70, 0.80]", notes: "free note" }),
        cand({ candidate: "B", p0_constraint: "BLOCK", axes: axes(1, 1, 1, 1) }),
        cand({ candidate: "C", p0_constraint: "CHECK", axes: axes(null, null, null, null) }),
    ]);
    for (const rec of result.records) {
        for (const key of Object.keys(rec)) {
            assert.ok(allowed.has(key), `record key ${key} is not defined in the schema`);
            assert.ok(!forbidden.has(key), `record key ${key} is forbidden`);
        }
        for (const key of required)
            assert.ok(key in rec, `record is missing required key ${key}`);
        assert.ok(["EXECUTE", "REVIEW", "HOLD", "DROP"].includes(rec.verdict));
        assert.ok(["PASS", "BLOCK", "CHECK"].includes(rec.p0_constraint));
        assert.deepEqual(Object.keys(rec.axes).sort(), ["F", "I", "S", "U"]);
        assert.deepEqual(Object.keys(rec.claim_axes).sort(), ["C", "E", "G", "Q", "X"]);
        for (const key of AXIS_KEYS) {
            const v = rec.axes[key];
            assert.ok(v === null || (typeof v === "number" && v >= 0 && v <= 1));
        }
        assert.ok(rec.max_regret === null || ["LOW", "MED", "HIGH"].includes(rec.max_regret));
        assert.ok(rec.pareto_non_dominated === null || typeof rec.pareto_non_dominated === "boolean");
    }
    // The schema's own examples must also pass this router's validator.
    for (const example of schema.examples) {
        const routed = routeCandidates([{ ...example, verdict: undefined, pareto_non_dominated: undefined, max_regret: undefined }]);
        assert.equal(routed.records.length, 1);
    }
});
test("compact table shows null explicitly and reports every candidate", () => {
    const result = routeCandidates([
        cand({ candidate: "A", p0_constraint: "PASS", axes: axes(0.92, 0.85, 0.88, 0.75) }),
        cand({ candidate: "B", p0_constraint: "PASS", axes: axes(0.95, 0.6, 0.4, 0.9) }),
        cand({ candidate: "C", p0_constraint: "PASS", axes: axes(0.7, 0.6, 0.5, 0.5) }),
        cand({ candidate: "D", p0_constraint: "CHECK", axes: axes(null, 0.8, 0.8, 0.8) }),
    ]);
    const table = formatCompact(result);
    const lines = table.trimEnd().split("\n");
    assert.ok(lines[0].startsWith(`jev-router v${VERSION} (policy ${POLICY_VERSION};`));
    assert.ok(lines[1].includes("candidate") && lines[1].includes("Verdict"));
    assert.ok(table.includes("EXECUTE"));
    assert.ok(table.includes("HOLD"));
    assert.ok(table.includes("DROP"));
    assert.ok(table.includes("REVIEW"));
    assert.ok(table.includes("null"));
    assert.ok(lines[lines.length - 1].startsWith("Summary: 1 EXECUTE, 1 REVIEW, 1 HOLD, 1 DROP"));
    assert.equal(table.trimEnd().split("\n").length, 4 + 2 + 1 + 2);
});
test("package.json version matches the tool version constant", () => {
    const pkgPath = findUp("tools/jev-router/package.json");
    const pkg = JSON.parse(readFileSync(pkgPath, "utf-8"));
    assert.equal(pkg.version, VERSION);
});
