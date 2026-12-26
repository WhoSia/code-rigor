#!/usr/bin/env node
import { readFileSync } from "node:fs";
import process from "node:process";
import { pathToFileURL } from "node:url";
import { POLICY_VERSION, VERSION } from "./constants.js";
import { formatCompact, formatJson } from "./format.js";
import { routeCandidates } from "./router.js";
import { JevRouterError } from "./validate.js";
export const USAGE = `jev-router ${VERSION} — deterministic multi-axis candidate router (zero LLM tokens)

Usage:
  jev-router route <candidates.json | -> [options]
  jev-router --help
  jev-router --version

Input: a JSON array of candidates. Each candidate carries:
  candidate (or id): string
  p0_constraint: "PASS" | "BLOCK" | "CHECK"
  axes: { "S": 0..1|null, "U": 0..1|null, "F": 0..1|null, "I": 0..1|null }
  designer_opinion | builder_note, skeptical_attack | skeptic_attack,
  reproducibility_evidence | auditor_evidence   (M37 three-role court; missing -> REVIEW)
  optional: lab_area, claim_axes, uncertainty_evidence, max_regret, cost_estimate,
            decided_on, policy_version, notes
  A single weighted-sum score field (score, weighted_score, total_score, composite_score, ...)
  is rejected: this router never collapses axes into one number.

Fixed routing order (M8):
  1. P0 non-compensable gate    BLOCK -> DROP; CHECK -> REVIEW (locked)
  2. Pareto non-dominated set   null axes stay incomparable and preserved (never coerced to 0)
  3. Minimax regret             r_j = max_j - x_j over the non-dominated set; R = max_j r_j
                                LOW < 0.20, MED < 0.40, HIGH >= 0.40 (configurable)
  4. Pruning-First cap          --max-active N (default 3) EXECUTE slots; the rest -> HOLD
  5. M37 three-role court       missing role evidence demotes EXECUTE -> REVIEW

Options:
  --format <compact|json>    output format (default: compact)
  --max-active <N>           cap how many candidates may leave as EXECUTE (default 3)
  --low <F>                  LOW threshold on max regret (default 0.20)
  --high <F>                 HIGH threshold on max regret (default 0.40)
  --policy-version <S>       contract version for records without one (default ${POLICY_VERSION})
  --decided-on <YYYY-MM-DD>  confirmation date for records without one
  -h, --help                 show this help
  --version                  print version

Exit codes: 0 routed; 2 usage, input or policy error (including a forbidden score field).
`;
function parseNumber(value, name) {
    if (value.trim() === "") {
        throw new JevRouterError("INVALID_OPTIONS", `${name} expects a number, got ${JSON.stringify(value)}`);
    }
    const n = Number(value);
    if (!Number.isFinite(n)) {
        throw new JevRouterError("INVALID_OPTIONS", `${name} expects a number, got ${JSON.stringify(value)}`);
    }
    return n;
}
/** Run the CLI with injected IO so it can be tested in-process. Returns the exit code. */
export function runCli(io) {
    const args = io.argv;
    try {
        if (args.length === 0 || args.includes("--help") || args.includes("-h")) {
            io.stdout(USAGE);
            return 0;
        }
        if (args.includes("--version")) {
            io.stdout(`jev-router ${VERSION}\n`);
            return 0;
        }
        if (args[0] !== "route") {
            throw new JevRouterError("INVALID_OPTIONS", `unknown command: ${args[0] ?? ""}`);
        }
        let inputPath = null;
        let format = "compact";
        let maxActive;
        let lowThreshold;
        let highThreshold;
        let policyVersion;
        let decidedOn;
        for (let i = 1; i < args.length; i++) {
            const arg = args[i];
            const next = () => {
                const value = args[i + 1];
                if (value === undefined) {
                    throw new JevRouterError("INVALID_OPTIONS", `option ${arg} needs a value`);
                }
                i += 1;
                return value;
            };
            if (arg === "--format") {
                const value = next();
                if (value !== "compact" && value !== "json") {
                    throw new JevRouterError("INVALID_OPTIONS", `--format expects compact or json, got ${value}`);
                }
                format = value;
            }
            else if (arg === "--max-active") {
                maxActive = parseNumber(next(), "--max-active");
            }
            else if (arg === "--low") {
                lowThreshold = parseNumber(next(), "--low");
            }
            else if (arg === "--high") {
                highThreshold = parseNumber(next(), "--high");
            }
            else if (arg === "--policy-version") {
                policyVersion = next();
            }
            else if (arg === "--decided-on") {
                decidedOn = next();
            }
            else if (arg.startsWith("-") && arg !== "-") {
                throw new JevRouterError("INVALID_OPTIONS", `unknown option: ${arg}`);
            }
            else if (inputPath === null) {
                inputPath = arg;
            }
            else {
                throw new JevRouterError("INVALID_OPTIONS", `unexpected argument: ${arg}`);
            }
        }
        if (inputPath === null) {
            throw new JevRouterError("INVALID_OPTIONS", "missing input file (use - for stdin)");
        }
        let text;
        try {
            text = inputPath === "-" ? io.readStdin() : io.readFile(inputPath);
        }
        catch (err) {
            throw new JevRouterError("INVALID_INPUT", `cannot read input: ${err.message}`);
        }
        let parsed;
        try {
            parsed = JSON.parse(text);
        }
        catch (err) {
            throw new JevRouterError("INVALID_INPUT", `input is not valid JSON: ${err.message}`);
        }
        const opts = {};
        if (maxActive !== undefined)
            opts.maxActive = maxActive;
        if (lowThreshold !== undefined)
            opts.lowThreshold = lowThreshold;
        if (highThreshold !== undefined)
            opts.highThreshold = highThreshold;
        if (policyVersion !== undefined)
            opts.policyVersion = policyVersion;
        if (decidedOn !== undefined)
            opts.decidedOn = decidedOn;
        const result = routeCandidates(parsed, opts);
        io.stdout(format === "json" ? formatJson(result) : formatCompact(result));
        return 0;
    }
    catch (err) {
        if (err instanceof JevRouterError) {
            io.stderr(`jev-router: ${err.code}: ${err.message}\n`);
        }
        else {
            io.stderr(`jev-router: ${err.message}\n`);
        }
        return 2;
    }
}
const invokedDirectly = process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href;
if (invokedDirectly) {
    process.exitCode = runCli({
        argv: process.argv.slice(2),
        readStdin: () => readFileSync(0, "utf8"),
        readFile: (path) => readFileSync(path, "utf8"),
        stdout: (text) => process.stdout.write(text),
        stderr: (text) => process.stderr.write(text),
    });
}
