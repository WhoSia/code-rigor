# code-rigor

**Anti-vibe-coding gates for coding agents — grounded in classic computer science, executed as code.**

Your agent can write a sorting loop in two seconds. This skill makes it *say why the loop is O(n)* before it ships. Seven deterministic, zero-token gates turn 8 pillars of CS fundamentals into line-level findings with a one-line fix and the primary source that justifies the rule. One portable `SKILL.md` for Claude Code, Codex, Cursor, Gemini CLI, OpenCode and any MCP host. Since v0.2.0 it also ships **`jev-router`**: a deterministic, zero-token candidate router (P0 gate → Pareto → minimax regret → Pruning-First cap → three-role court).

```text
$ python3 gates/code_rigor.py check evals/fixtures/bad_vibe.py --brief
evals/fixtures/bad_vibe.py:5 ERROR G5_SECRET_OR_UNSAFE: Hard-coded secret-like literal assigned to `API_KEY`.
    FIX: Read the secret from an environment variable or a vault at runtime; rotate the committed value.
evals/fixtures/bad_vibe.py:12 ERROR G1_NESTED_SCAN: Loop nested 2 levels deep over input-sized data: worst case O(n^2).
    FIX: Replace the inner linear scan with a dict/set lookup, sort + two-pointer, prefix sums or a heap; state the worst-case complexity in a comment.
...
code-rigor v0.2.0: 7 error(s), 5 warning(s) in 1 file(s)
NEXT: fix evals/fixtures/bad_vibe.py:5 [G5_SECRET_OR_UNSAFE] — Read the secret from an environment variable or a vault at runtime; rotate the committed value. Then re-run: python3 gates/code_rigor.py check evals/fixtures/bad_vibe.py
```

## Why

Prompt-only rules get diluted as a session grows, and the same model that wrote the code grades its own work. `code-rigor` moves the verdict **outside the model**: rules live in `gates/code_rigor.py`, thresholds are data, and the only instruction the agent needs at that moment is the `FIX:` line. It is read-only, stdlib-only, offline, and takes milliseconds.

## Install

```bash
# Agent Skills standard (Claude Code, Codex, Cursor, Gemini CLI, OpenCode, ...)
npx skills add WhoSia/code-rigor --path skills/code-rigor

# or clone and use directly
git clone https://github.com/WhoSia/code-rigor && cd code-rigor
python3 gates/code_rigor.py selftest
```

Python 3.10+. No dependencies. `jev-router` needs Node 18+ (its compiled `dist/` ships in the repo; no install step).

## Use

```bash
python3 gates/code_rigor.py check src/                    # text: findings + NEXT line
python3 gates/code_rigor.py check src/ --brief            # top 5 findings only
python3 gates/code_rigor.py check src/ --format json      # validates against schemas/gate_report.schema.json
python3 gates/code_rigor.py check src/ --format agents    # AGENTS.md checklist
python3 gates/code_rigor.py check src/ --strict           # warnings fail too (CI)
python3 gates/code_rigor.py list                          # gate catalogue + classic sources
python3 gates/code_rigor.py selftest
```

Exit codes: `0` clean, `1` errors (or warnings with `--strict`), `2` usage/IO.

### The 5-step loop baked into the skill

1. **Contract first** — docstring pre/post/invariant + type hints + `assert`/`raise`. *(Hoare 1969 · Meyer 1992)*
2. **Choose the structure** — name the data structure and cost before the body. *(Dijkstra 1959 · Codd 1970)*
3. **One small slice** — split on information-hiding boundaries. *(Parnas 1972)*
4. **Run the gate, fix the top finding, re-run.**
5. **Verify, then declare done** — gate + tests both pass.

## The 7 gates

| Gate | Catches | Classic anchor |
|---|---|---|
| `G1_NESTED_SCAN` | nested unbounded loops; `in <name>` inside a loop; string `+=` in a loop (small constant grids and element-of-outer-loop walks are excluded — see v0.2.0 notes) | Dijkstra 1959; CLRS 4e |
| `G2_ERROR_SWALLOW` | `except: pass` / `continue`; bare `except:` | Saltzer & Schroeder 1975 |
| `G3_REGEX_NESTED` | quantified group containing a quantifier (`(a+)+`, `(.*)*`) | Chomsky 1959; Ford 2004 |
| `G4_SQL_UNSAFE` | interpolated SQL; DELETE/UPDATE without WHERE; `SELECT *`; no PK | Codd 1970; Chamberlin & Boyce 1974; Selinger 1979 |
| `G5_SECRET_OR_UNSAFE` | hard-coded secrets; `verify=False`; home paths; dynamic `eval`; `0o777`; `shell=True` | Saltzer & Schroeder 1975; Thompson 1984 |
| `G6_CONTRACT_MISSING` | public function without docstring, guard, or types | Hoare 1969; Floyd 1967; Meyer 1992 |
| `G7_COMPLEXITY_BUDGET` | >50-line function; nesting >4; >6 params | Parnas 1972; Brooks 1987; Ousterhout 2018 |

Thresholds: `--config thresholds.json` (`max_function_lines`, `max_nesting_depth`, `max_params`, `loop_depth_error`, `min_secret_length`, `brief_limit`, `text_limit`, `constant_loop_max`).

## What's new in 0.2.0

Field-testing on real repositories caught four gate bugs, now fixed with regression tests (see `CHANGELOG.md`):

- **`.mjs`/`.cjs`/`.mts`/`.cts` are scanned in directory mode.** The default extension list skipped ES-module and CommonJS JavaScript/TypeScript files entirely unless each file was named on the command line.
- **Single-line loop bodies no longer leak brace depth.** `for (...) { ... }` on one line used to add +1 to the nesting depth for every later line. The brace scanner now walks braces in order, is quote- and comment-aware, and only counts *unbounded* loop levels.
- **Fixed grids and O(V+E) walks are no longer reported as O(n²).** In Python and brace languages, loops over a small constant iterable (literal tuple/list/set/dict, `range(3)`, a module or local constant, a `const` array, a Rust `0..N` range) or over an element bound by an enclosing loop (`for row in rows: for cell in row:`) add at most a constant factor, so they do not deepen the O(n^k) count. Nested scans over the same or another input-sized collection still error. `constant_loop_max` (default 64) bounds what counts as "small constant".
- **Inline `ignore[GATE]` comments cover the whole flagged loop chain.** A comment on an outer loop header now silences the finding reported on the inner loop line (still only that gate, still never serialized into the report).
- **Rust (`.rs`) coverage pinned** by regression tests (nested errors, constant range/array grids, single-line loops, inline ignore).

New in 0.2.0: **`jev-router`** — deterministic multi-axis candidate routing (see below).

## jev-router — deterministic candidate routing (zero LLM tokens)

`tools/jev-router` ranks candidate options without a single weighted score and without a model call. Input is a JSON array of candidates; output is one ledger record per candidate (validated against `schemas/decision_ledger.schema.json`) plus a trace.

```bash
node tools/jev-router/dist/src/cli.js route candidates.json             # compact table
node tools/jev-router/dist/src/cli.js route candidates.json --format json
node tools/jev-router/dist/src/cli.js route - --max-active 2 < candidates.json
```

```text
jev-router v0.2.0 (policy 2026-12-26.1; max-active 3; LOW < 0.20 <= MED < 0.40 <= HIGH)
candidate  P0     S     U     F     I     Pareto  R            Verdict  Note
---------  -----  ----  ----  ----  ----  ------  -----------  -------  ----------------------------
A          PASS   0.92  0.85  0.88  0.75  yes     LOW(0.150)   EXECUTE  R:LOW
B          PASS   0.95  0.60  0.40  0.90  yes     HIGH(0.480)  HOLD     R:HIGH
D          CHECK  null  null  null  null  yes     null         REVIEW   P0=CHECK; axes null: S,U,F,I
C          PASS   0.70  0.60  0.50  0.50  no      null         DROP     dominated by A

Summary: 1 EXECUTE, 1 REVIEW, 1 HOLD, 1 DROP (4 candidate(s))
```

The fixed order (never reordered, never weighted):

1. **P0 non-compensable gate** — `BLOCK → DROP`; `CHECK → REVIEW` (locked).
2. **Pareto non-dominated set** — A dominates B only with all four axes `≥` and one `>`; any `null` axis makes a candidate incomparable and is preserved (null is **never** replaced with 0).
3. **Minimax regret** over the non-dominated set — `r_j = max_j − x_j`, `R = max_j r_j`; `LOW < 0.20`, `MED < 0.40`, `HIGH ≥ 0.40` (null axis → `max_regret` null); survivors are sorted by `R`.
4. **Pruning-First cap** — `--max-active N` (default 3) caps how many candidates may leave as `EXECUTE`; the lowest-regret overflow is parked as `HOLD`.
5. **M37 three-role court** — missing designer / skeptical / auditor evidence demotes `EXECUTE → REVIEW`.

A single weighted-sum score field (`score`, `weighted_score`, `total_score`, `composite_score`, `weighted_sum`, ...) anywhere in the input is **rejected** (exit 2). Full docs: `tools/jev-router/README.md`.

## Eight pillars, not one book

Data structures & algorithms · relational theory & SQL · Hoare logic, contracts & formal methods · modularity & design · compilers, parsing & grammars · distributed systems & consistency · theory of computation & information theory · security & reliability.

`skills/code-rigor/references/classics.md` is the verified reading list (104 works; every DOI checked against Crossref, every ISBN against OpenLibrary, every OA link answered HTTP 200/206).

## Proven on a before/after pair

```bash
$ python3 evals/run_eval.py
| fixture | errors | warnings | gates hit | exit |
| `bad_vibe.py` (before) | 7 | 5 | G1,G2,G3,G4,G5,G6 | 1 |
| `clean_cs.py` (after)  | 0 | 0 | —                  | 0 |
EVAL PASS

$ python3 evals/trigger_check.py
trigger_check: 12/12 (pos 6/6, neg 6/6)

$ python3 -m unittest discover -s tests
Ran 97 tests ... OK

$ cd tools/jev-router && npm install && npm test   # dev only: typescript + @types/node
# tests 31 / pass 31 / fail 0
```

## Repo map

```
skills/code-rigor/SKILL.md            portable Agent Skill (frontmatter follows agentskills.io spec)
skills/code-rigor/references/         classics.md (verified reading list) · ko.md (Korean summary)
gates/code_rigor.py                   the checker (stdlib only, read-only)
tests/test_code_rigor.py              97 unittest cases
evals/                                before/after fixtures, run_eval.py, trigger_check.py, cases/trigger.json
schemas/gate_report.schema.json       JSON Schema for --format json
schemas/decision_ledger.schema.json   JSON Schema for jev-router records
tools/jev-router/                     TypeScript strict router (zero runtime deps) + compiled dist + 31 tests
adapters/mcp-hub/                     thin wrapper pointer; see MCP_HUB_ADAPTER_SPEC.md
CHANGELOG.md                          release notes
THIRD_PARTY_NOTICES.md                adopted ideas, licenses, attribution
CONTRIBUTING.md                       contribution rules
LICENSE                               MIT
```

## Use in CI

```yaml
- name: code-rigor gate
  run: python3 gates/code_rigor.py check src/ --strict
- name: jev-router tests
  run: cd tools/jev-router && npm install && npm test
```

## Dogfooding

`python3 gates/code_rigor.py check gates/code_rigor.py` → **0 errors, 7 warnings** (G7: the single-file checker is large; splitting is v0.3 work). AST-walk loops are acknowledged with the documented `# code-rigor: ignore-file G1_NESTED_SCAN — …` directive.

## Attribution & license

MIT. Ideas adopted from MIT/CC0 projects are listed with their notices in `THIRD_PARTY_NOTICES.md`; no text or code is copied from non-permissive sources.

## Contributing

One gate per PR. Every gate needs: a classic citation, a failing fixture, a clean fixture, unit tests, and an entry in `evals/cases/trigger.json` only if the skill description changes. Threshold changes need a measured before/after. See `CONTRIBUTING.md`.
