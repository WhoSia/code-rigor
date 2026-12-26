import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { VERSION, routeCandidates, runCli } from "../src/index.js";
const SAMPLE = [
    {
        candidate: "A",
        p0_constraint: "PASS",
        axes: { S: 0.92, U: 0.85, F: 0.88, I: 0.75 },
        designer_opinion: "draft from existing measurements",
        skeptical_attack: "citations not verified yet",
        reproducibility_evidence: "commit 5, tests 5/5",
    },
    {
        candidate: "B",
        p0_constraint: "PASS",
        axes: { S: 0.95, U: 0.6, F: 0.4, I: 0.9 },
        designer_opinion: "one more experiment",
        skeptical_attack: "costly and hard to undo",
        reproducibility_evidence: "not run yet",
    },
    {
        candidate: "C",
        p0_constraint: "PASS",
        axes: { S: 0.7, U: 0.6, F: 0.5, I: 0.5 },
        designer_opinion: "tooling note",
        skeptical_attack: "already covered",
        reproducibility_evidence: "n/a",
    },
];
function makeIO(argv, stdin = "", files = {}) {
    let stdout = "";
    let stderr = "";
    const io = {
        argv,
        readStdin: () => stdin,
        readFile: (path) => {
            const content = files[path];
            if (content === undefined)
                throw new Error(`ENOENT: no such file ${path}`);
            return content;
        },
        stdout: (text) => {
            stdout += text;
        },
        stderr: (text) => {
            stderr += text;
        },
    };
    return { io, out: () => stdout, err: () => stderr };
}
test("--help and --version exit 0 without input", () => {
    const help = makeIO(["--help"]);
    assert.equal(runCli(help.io), 0);
    assert.ok(help.out().includes("Usage:"));
    assert.ok(help.out().includes("--max-active"));
    const noArgs = makeIO([]);
    assert.equal(runCli(noArgs.io), 0);
    assert.ok(noArgs.out().includes("jev-router"));
    const version = makeIO(["--version"]);
    assert.equal(runCli(version.io), 0);
    assert.equal(version.out(), `jev-router ${VERSION}\n`);
});
test("compact route from stdin prints a table with the summary line", () => {
    const { io, out, err } = makeIO(["route", "-"], JSON.stringify(SAMPLE));
    assert.equal(runCli(io), 0, err());
    const lines = out().trimEnd().split("\n");
    assert.ok(lines[0].startsWith(`jev-router v${VERSION}`));
    assert.ok(out().includes("EXECUTE"));
    assert.ok(out().includes("HOLD"));
    assert.ok(out().includes("DROP"));
    assert.ok(lines[lines.length - 1].startsWith("Summary: 1 EXECUTE, 0 REVIEW, 1 HOLD, 1 DROP"));
});
test("json route from a file matches the module API byte for byte", () => {
    const { io, out } = makeIO(["route", "candidates.json", "--format", "json"], "", {
        "candidates.json": JSON.stringify(SAMPLE),
    });
    assert.equal(runCli(io), 0);
    const expected = routeCandidates(SAMPLE);
    assert.deepEqual(JSON.parse(out()), expected);
    assert.ok(out().endsWith("\n"));
});
test("a single weighted-sum score field is rejected with exit 2", () => {
    const bad = [{ ...SAMPLE[0], weighted_score: 0.93 }];
    const { io, out, err } = makeIO(["route", "-"], JSON.stringify(bad));
    assert.equal(runCli(io), 2);
    assert.equal(out(), "");
    assert.ok(err().includes("FORBIDDEN_SCORE_FIELD"));
    assert.ok(err().includes("weighted_score"));
    const nested = [{ ...SAMPLE[0], metrics: { total_score: 1 } }];
    const nestedIO = makeIO(["route", "-"], JSON.stringify(nested));
    assert.equal(runCli(nestedIO.io), 2);
    assert.ok(nestedIO.err().includes("FORBIDDEN_SCORE_FIELD"));
});
test("bad input, usage and option errors exit 2 with a message on stderr", () => {
    const cases = [
        [["route", "missing.json"], "", "INVALID_INPUT"],
        [["route", "-"], "{not json", "INVALID_INPUT"],
        [["route", "-"], JSON.stringify({ candidates: SAMPLE }), "INVALID_INPUT"],
        [["route", "-"], JSON.stringify([]), "INVALID_INPUT"],
        [["route"], "", "INVALID_OPTIONS"],
        [["route", "-", "--format", "xml"], JSON.stringify(SAMPLE), "INVALID_OPTIONS"],
        [["route", "-", "--max-active", "0"], JSON.stringify(SAMPLE), "INVALID_OPTIONS"],
        [["route", "-", "--low", "0.5", "--high", "0.4"], JSON.stringify(SAMPLE), "INVALID_OPTIONS"],
        [["route", "-", "--bogus"], JSON.stringify(SAMPLE), "INVALID_OPTIONS"],
        [["unknown"], "", "INVALID_OPTIONS"],
        [["route", "-", "--decided-on", "2026-13-01"], JSON.stringify(SAMPLE), "INVALID_OPTIONS"],
    ];
    for (const [argv, stdin, code] of cases) {
        const { io, out, err } = makeIO(argv, stdin);
        assert.equal(runCli(io), 2, `argv=${argv.join(" ")}`);
        assert.equal(out(), "");
        assert.ok(err().startsWith("jev-router: "), err());
        assert.ok(err().includes(code), `expected ${code} in: ${err()}`);
    }
});
test("--max-active caps EXECUTE slots and parks the rest as HOLD", () => {
    const five = [
        { candidate: "E1", axes: { S: 1, U: 0.98, F: 0.98, I: 0.98 } },
        { candidate: "E2", axes: { S: 0.98, U: 1, F: 0.98, I: 0.98 } },
        { candidate: "E3", axes: { S: 0.98, U: 0.98, F: 1, I: 0.98 } },
        { candidate: "E4", axes: { S: 0.98, U: 0.98, F: 0.98, I: 1 } },
        { candidate: "E5", axes: { S: 0.99, U: 0.99, F: 0.99, I: 0.99 } },
    ].map((row) => ({ ...SAMPLE[0], ...row, p0_constraint: "PASS" }));
    const { io, out } = makeIO(["route", "-", "--format", "json", "--max-active", "2"], JSON.stringify(five));
    assert.equal(runCli(io), 0);
    const result = JSON.parse(out());
    assert.equal(result.thresholds.maxActive, 2);
    assert.equal(result.records.filter((r) => r.verdict === "EXECUTE").length, 2);
    assert.equal(result.records.filter((r) => r.verdict === "HOLD").length, 3);
});
test("--decided-on, --policy-version, --low and --high reach the records", () => {
    const { io, out } = makeIO(["route", "-", "--format", "json", "--decided-on", "2026-12-26", "--policy-version", "2026-12-26.1", "--low", "0.1", "--high", "0.5"], JSON.stringify(SAMPLE));
    assert.equal(runCli(io), 0);
    const result = JSON.parse(out());
    for (const rec of result.records) {
        assert.equal(rec.decided_on, "2026-12-26");
        assert.equal(rec.policy_version, "2026-12-26.1");
    }
    const b = result.records.find((r) => r.candidate === "B");
    assert.equal(b?.max_regret, "MED");
    assert.equal(b?.verdict, "REVIEW");
    assert.deepEqual(result.thresholds, { low: 0.1, high: 0.5, maxActive: 3 });
});
test("compiled CLI runs as a subprocess (entry point detection and exit codes)", () => {
    const cliPath = fileURLToPath(new URL("../src/cli.js", import.meta.url));
    const version = execFileSync(process.execPath, [cliPath, "--version"], { encoding: "utf8" });
    assert.equal(version, `jev-router ${VERSION}\n`);
    const dir = mkdtempSync(join(tmpdir(), "jev-router-"));
    try {
        const file = join(dir, "candidates.json");
        writeFileSync(file, JSON.stringify(SAMPLE), "utf8");
        const ok = execFileSync(process.execPath, [cliPath, "route", file, "--format", "json"], { encoding: "utf8" });
        assert.equal(JSON.parse(ok).summary.EXECUTE, 1);
        const badFile = join(dir, "bad.json");
        writeFileSync(badFile, JSON.stringify([{ ...SAMPLE[0], score: 0.5 }]), "utf8");
        let failed = false;
        try {
            execFileSync(process.execPath, [cliPath, "route", badFile], { encoding: "utf8", stdio: "pipe" });
        }
        catch (err) {
            failed = true;
            const e = err;
            assert.equal(e.status, 2);
            assert.ok(String(e.stderr).includes("FORBIDDEN_SCORE_FIELD"));
        }
        assert.ok(failed, "CLI should exit 2 for a forbidden score field");
    }
    finally {
        rmSync(dir, { recursive: true, force: true });
    }
});
