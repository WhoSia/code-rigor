# jev-router

**Deterministic multi-axis candidate router — zero LLM tokens, zero runtime dependencies, no single weighted score.**

`jev-router` turns a JSON array of candidate options into ledger records with a verdict in `{EXECUTE, REVIEW, HOLD, DROP}`. Every step is arithmetic on 0–1 ordinal judgements plus presence/absence checks. There is no model call, no randomisation, no clock, no network — the same input always yields byte-identical output.

Part of [code-rigor](https://github.com/WhoSia/code-rigor) v0.2.0.

## Rules

1. **No single weighted-sum score.** Axes are never added or averaged. A `score` / `weighted_score` / `total_score` / `composite_score` (or any `*score`, `weighted_*`) field anywhere in the input is rejected with exit code 2.
2. **P0 is non-compensable.** `BLOCK` → `DROP` before any scoring; `CHECK` → `REVIEW` (locked) regardless of the axes.
3. **Scores are 0–1 ordinal judgements, not probabilities.**
4. **Missing values stay `null`.** A `null` axis makes a candidate incomparable (kept in the non-dominated set) and its regret `null`. Null is never replaced with 0.
5. **The three roles are separate fields.** Designer, skeptical reviewer and reproducibility auditor are never merged into one opinion paragraph.

## Routing order (fixed)

| Step | Rule | Effect |
|---|---|---|
| 1. P0 gate | `p0_constraint` | `BLOCK → DROP` (removed before Pareto); `CHECK → REVIEW` (locked) |
| 2. Pareto | A dominates B iff both are fully scored, `A ≥ B` on S, U, F, I and `A > B` on at least one | dominated → `DROP`; a `null` axis makes the pair incomparable → both kept |
| 3. Minimax regret | over the non-dominated set: `r_j = max_j − x_j`, `R = max_j r_j` | `R < 0.20` LOW · `0.20 ≤ R < 0.40` MED · `R ≥ 0.40` HIGH; survivors sorted by `R` |
| 4. Pruning-First cap | at most `--max-active N` candidates leave as `EXECUTE` (default 3) | lowest-regret overflow `EXECUTE → HOLD` (`HOLD`, revisit next cycle) |
| 5. M37 three-role court | designer, skeptical, auditor evidence must all be non-empty | missing evidence → `EXECUTE → REVIEW` |

PASS verdict table (first matching row): dominated → `DROP`; incomplete axes → `REVIEW`; HIGH → `HOLD`; MED → `REVIEW`; LOW + three roles complete → `EXECUTE`; LOW + role evidence missing → `REVIEW`.

## Quick start

```bash
# compiled dist ships in the repo; Node 18+ is all you need
node tools/jev-router/dist/src/cli.js route candidates.json
node tools/jev-router/dist/src/cli.js route candidates.json --format json
node tools/jev-router/dist/src/cli.js route - --max-active 2 < candidates.json
node tools/jev-router/dist/src/cli.js --help
```

```text
$ node tools/jev-router/dist/src/cli.js route candidates.json
jev-router v0.2.0 (policy 2026-12-26.1; max-active 3; LOW < 0.20 <= MED < 0.40 <= HIGH)
candidate  P0     S     U     F     I     Pareto  R            Verdict  Note
---------  -----  ----  ----  ----  ----  ------  -----------  -------  ----------------------------
A          PASS   0.92  0.85  0.88  0.75  yes     LOW(0.150)   EXECUTE  R:LOW
B          PASS   0.95  0.60  0.40  0.90  yes     HIGH(0.480)  HOLD     R:HIGH
D          CHECK  null  null  null  null  yes     null         REVIEW   P0=CHECK; axes null: S,U,F,I
C          PASS   0.70  0.60  0.50  0.50  no      null         DROP     dominated by A

Summary: 1 EXECUTE, 1 REVIEW, 1 HOLD, 1 DROP (4 candidate(s))
```

Exit codes: `0` routed; `2` usage, input or policy error (including a forbidden score field). Errors go to stderr as `jev-router: <CODE>: <message>`.

## Input

A non-empty JSON array of candidate objects.

| Field | Required | Type | Notes |
|---|---|---|---|
| `candidate` (alias `id`) | yes | string | unique within one run |
| `p0_constraint` | yes | `"PASS" \| "BLOCK" \| "CHECK"` | non-compensable gate |
| `axes` | yes | `{S,U,F,I}` each `0..1` or `null` | all four keys required; unknown keys rejected |
| `designer_opinion` (alias `builder_note`) | for EXECUTE | string \| null | M37 role 1 |
| `skeptical_attack` (alias `skeptic_attack`) | for EXECUTE | string \| null | M37 role 2 |
| `reproducibility_evidence` (alias `auditor_evidence`) | for EXECUTE | string \| null | M37 role 3 |
| `lab_area` | no | string \| null | free label |
| `claim_axes` | no | `{E,C,G,X,Q}` each `0..1` or `null` | echoed; defaults to all null |
| `uncertainty_evidence` | no | string \| null | echoed |
| `max_regret` | no | `"LOW" \| "MED" \| "HIGH" \| null` | recomputed from the axes; a disagreement is recorded in `notes` |
| `cost_estimate` | no | string \| number \| null | echoed in `trace` only; never folded into a score |
| `decided_on` | no | `YYYY-MM-DD` \| null | falls back to `--decided-on` |
| `policy_version` | no | string \| null | falls back to `--policy-version` (default `2026-12-26.1`) |
| `notes` | no | string \| null | router reasons are appended |

A canonical field and its alias must not disagree; a blank string counts as missing evidence.

## Output

`--format json` prints the envelope:

```json
{
  "tool": "jev-router",
  "version": "0.2.0",
  "policyVersion": "2026-12-26.1",
  "thresholds": { "low": 0.2, "high": 0.4, "maxActive": 3 },
  "summary": { "total": 3, "EXECUTE": 1, "REVIEW": 0, "HOLD": 1, "DROP": 1 },
  "records": [ /* one LedgerRecord per candidate, conforming to schemas/decision_ledger.schema.json */ ],
  "trace": [ /* per-candidate: rank, regretValue, dominatedBy, missingAxes, missingRoles, cappedByPruning, costEstimate, reasons */ ]
}
```

Each `records[]` entry uses exactly the property names of `schemas/decision_ledger.schema.json` (`candidate`, `lab_area`, `p0_constraint`, `axes`, `claim_axes`, `uncertainty_evidence`, `pareto_non_dominated`, `max_regret`, `designer_opinion`, `skeptical_attack`, `reproducibility_evidence`, `verdict`, `decided_on`, `policy_version`, `notes`) — no extra keys. `notes` carries the routing reasons (prefixed by any input note).

Records are ordered: Pareto survivors by ascending regret (computed first, null-regret survivors next), then dominated candidates, then P0-blocked candidates; ties by candidate name (code-unit order).

## Module API

```ts
import { routeCandidates, formatCompact, formatJson } from "./tools/jev-router/dist/src/index.js";

const result = routeCandidates(inputArray, { maxActive: 3 });
```

Exports: `routeCandidates` / `route`, `validateCandidates`, `normalizeCandidate`, `resolveOptions`, `isForbiddenScoreKey`, `formatCompact`, `formatJson`, `runCli`, `JevRouterError`, `VERSION`, `POLICY_VERSION`, thresholds constants, and all TypeScript types.

Options: `maxActive` (default 3, integer ≥ 1), `lowThreshold` (0.20), `highThreshold` (0.40), `policyVersion`, `decidedOn`.

## CLI options

```text
--format <compact|json>    default compact
--max-active <N>           EXECUTE slots (default 3)
--low <F>                  LOW threshold on max regret (default 0.20)
--high <F>                 HIGH threshold on max regret (default 0.40)
--policy-version <S>       default record contract version
--decided-on <YYYY-MM-DD>  default record date
-h, --help · --version
```

## Development

```bash
cd tools/jev-router
npm install            # devDependencies only: typescript, @types/node
npm run typecheck      # tsc strict (noUncheckedIndexedAccess, exactOptionalPropertyTypes, ...)
npm test               # build + node --test (31 tests)
```

- Source: `src/{types,constants,validate,router,format,cli,index}.ts`
- Compiled output (committed so the CLI needs no build): `dist/src/*.js` + `.d.ts`
- Tests: `test/router.test.ts` (core, schema conformance), `test/cli.test.ts` (formats, exit codes, subprocess)
- **Runtime dependencies: none.** Node built-ins only (`node:fs`, `node:process`, `node:url`).

## License

MIT — see the repository `LICENSE`.
