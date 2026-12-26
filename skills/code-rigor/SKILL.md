---
name: code-rigor
description: "Deterministic anti-vibe-coding gates for coding agents, grounded in classic computer science: data structures and complexity bounds, relational design and SQL safety, Hoare contracts and invariants, modularity, parsing, distributed consistency, computability, and security. Use before committing or reviewing code, when writing SQL, loops, regex, exception handling, secrets, or refactoring, and when a coding agent may produce quick vibe-coded fixes without complexity bounds, invariants, or parameterized queries. Run the code-rigor (CS fundamentals) gate on source files (src/) to get line-level findings and a one-line fix for the top findings."
license: MIT
compatibility: "Python 3.10+ (stdlib only). No network. Runs on any OS; read-only. jev-router (optional): Node 18+."
metadata:
  version: "0.2.0"
  author: code-rigor contributors
  classic_sources: "references/classics.md"
---
# code-rigor

A deterministic, zero-token **CS fundamentals gate** for AI coding work. It turns eight pillars of classic computer science into 7 executable checks with line-level findings, a one-line fix, and the primary source that justifies the rule. Rules live in code (`gates/code_rigor.py`), not in a prompt you have to repeat; the failing line's `FIX:` is the only instruction you need at that moment.

**When to use:** before committing or reviewing code; whenever you write loops, SQL, regex, exception handlers, secrets/config, or refactor; whenever a request sounds like "make it work quickly".
**When not to use:** prose, design-only sketching with no code, or repos whose linter already enforces this (do not double-report).

## The loop (do not skip a step)

1. **Contract first.** Write the pre/postconditions, invariants and worst-case complexity as a docstring, type hints, and `assert`/`raise` guards. *Hoare 1969 · Floyd 1967 · Meyer 1992.*
2. **Choose the structure.** Name the data structure and its cost (dict/set lookup, heap, sorted list + two-pointer, index, column) before writing the body. *Dijkstra 1959 · Tarjan 1975 · Codd 1970.*
3. **Write one small slice.** One reason to change per function; split on information-hiding boundaries. *Parnas 1972 · Ousterhout 2018.*
4. **Run the gate; fix the top finding; re-run.**
   ```bash
   python3 gates/code_rigor.py check <path>            # human text + NEXT line
   python3 gates/code_rigor.py check <path> --brief    # top 5 only (low context)
   python3 gates/code_rigor.py check <path> --format json
   python3 gates/code_rigor.py check <path> --format agents   # AGENTS.md checklist
   ```
   Exit `0` = no errors, `1` = errors (or warnings under `--strict`), `2` = usage.
5. **Verify, then declare done.** Run the tests and the gate together. Never say "done" before both pass. If no test exists, write one that fails first.

## The gate output contract

- Each finding: `file:line SEVERITY GATE: message` + `FIX:` one-liner + `classic` citation.
- The last line is always `NEXT: …` — do exactly that, then re-run.
- The gate is **read-only**; it never edits code. Fixing is the agent's job.

## Eight pillars → rule → gate → failure

| Pillar | Classic anchor | Rule (one line) | Gate | Vibe-coded ✗ | CS-crafted ✓ |
|---|---|---|---|---|---|
| 1 Data structures & algorithms | Dijkstra 1959; CLRS 4e | State worst-case cost; no nested scan of input-sized data (small constant grids and element-of-outer-loop walks are excluded) | `G1_NESTED_SCAN` | `for a in xs: for b in xs: if a==b` | `seen=set()` / `dict` / sort+two-pointer, O(n) |
| 2 Relational design & SQL | Codd 1970; Chamberlin & Boyce 1974; Selinger 1979 | Parameterize values; explicit columns; WHERE on destructive SQL | `G4_SQL_UNSAFE` | `f"SELECT * FROM u WHERE id={uid}"` | `execute("SELECT id FROM u WHERE id = ?", (uid,))` |
| 3 Contracts & formal methods | Hoare 1969; Floyd 1967; Meyer 1992 | Pre/post/invariant + guard before the body | `G6_CONTRACT_MISSING` | `def total(xs): …` | docstring contract + types + `assert`/`raise` |
| 4 Modularity & design | Parnas 1972; Brooks 1987; Ousterhout 2018 | Hide information; small functions; bounded nesting | `G7_COMPLEXITY_BUDGET` | 90-line `do_everything`, 5-level `if` | ≤50-line boundary, guard clauses, helper |
| 5 Compilers & parsing | Chomsky 1959; Knuth 1965; Ford 2004 | Nested grammar → parser/stack, never a backtracking regex | `G3_REGEX_NESTED` | `r"(a+)+$"`, regex on HTML/JSON | tokenizer + stack, or linear pattern |
| 6 Distributed consistency | Lamport 1978; FLP 1985; Gilbert & Lynch 2002 | Name the consistency model; surface failures, retries, idempotency | `G2_ERROR_SWALLOW` | `except Exception: pass` | narrow catch, log context, re-raise / explicit result |
| 7 Computability & information | Turing 1936; Shannon 1948; Cook 1971 | Bounded loops, termination argument, information limits | `G1` / `G6` | unbounded `while True` with hidden exit | explicit bound + invariant |
| 8 Security & reliability | Saltzer & Schroeder 1975; Thompson 1984 | Least privilege, no secrets in code, safe defaults | `G5_SECRET_OR_UNSAFE` | `API_KEY="sk-…"`, `verify=False`, `/home/me/…` | env/vault, TLS on, relative config path |

Full citations and adoptable reading: `references/classics.md`.

## Gate catalogue (what fires, and the fix)

| Gate | Fires on | Severity | Fix (as printed) |
|---|---|---|---|
| `G1_NESTED_SCAN` | nested unbounded loops; `in <name>` inside a loop; `s += x` string concat in loop. Bounded by a small constant or an enclosing loop's element: excluded (v0.2.0) | error / warning | dict/set lookup, sort+two-pointer, `''.join` |
| `G2_ERROR_SWALLOW` | `except: pass` / `continue`; bare `except:` | error / warning | narrow catch, log, re-raise or explicit failure |
| `G3_REGEX_NESTED` | quantified group containing a quantifier | error | stack parser or linear pattern; atomic/possessive groups |
| `G4_SQL_UNSAFE` | interpolated SQL; DELETE/UPDATE without WHERE; `SELECT *`; table without PK | error / warning | parameterized query; explicit WHERE; list columns |
| `G5_SECRET_OR_UNSAFE` | secret-like literal; `verify=False`; home absolute path; `eval`/`exec` dynamic; `0o777`; `shell=True` | error / warning | env/vault; TLS on; config root; literal parser; least privilege |
| `G6_CONTRACT_MISSING` | public function with no docstring, no guard, no types | warning | write contract first (docstring + hints + assert/raise) |
| `G7_COMPLEXITY_BUDGET` | function >50 lines; >4 nesting; >6 params | warning | split on boundaries; guard clauses; param object |

Thresholds are data: override with `--config thresholds.json` (`max_function_lines`, `max_nesting_depth`, `max_params`, `loop_depth_error`, `min_secret_length`, `brief_limit`, `text_limit`, `constant_loop_max`). Directory mode scans `.py .sql .js .jsx .mjs .cjs .ts .tsx .mts .cts .go .rs .java .kt .rb .c .h .cpp .hpp .cs .sh`.

## Suppressing a gate (rare, narrow, with a reason)

- One line: append `# code-rigor: ignore[GATE_ID] reason` to the offending line (or to any loop-header line of the flagged loop chain).
- Whole file: add `# code-rigor: ignore-file GATE_ID reason` in a top comment.
- Only the exact gate id is suppressed; other gates still fire. Never suppress without a written reason, and never suppress `G2_ERROR_SWALLOW` or `G5_SECRET_OR_UNSAFE`.

## jev-router (v0.2.0) — route candidates without one weighted score

When several candidate options compete, route them in a fixed order instead of averaging them: `node tools/jev-router/dist/src/cli.js route candidates.json [--format json] [--max-active N]`.

1. **P0 gate** `BLOCK -> DROP`, `CHECK -> REVIEW` (locked); 2. **Pareto non-dominated set** (null axes stay incomparable, never coerced to 0); 3. **Minimax regret** (`R = max_j(max_j - x_j)`; `LOW < 0.20`, `MED < 0.40`, `HIGH >= 0.40`); 4. **Pruning-First cap** (`--max-active`, default 3, overflow `EXECUTE -> HOLD`); 5. **M37 three-role court** (missing designer / skeptical / auditor evidence demotes `EXECUTE -> REVIEW`).

A single weighted-sum score field (`score`, `weighted_score`, `total_score`, `composite_score`, ...) is rejected. Records follow `schemas/decision_ledger.schema.json`. Details: `tools/jev-router/README.md`.

## Hard stops

- Do not silence a gate by deleting the code's contract, narrowing `except` to `BaseException`, or adding a bare `try/except: pass`. Fix the cause; if a threshold is genuinely wrong, change the config with a comment and tell the user.
- Do not use regex to parse nested delimiters (HTML/JSON/code blocks).
- Do not hard-code secrets or personal paths, not even "temporarily".
- Do not claim completion without a passing gate run **and** a passing test.
- Do not copy code from non-permissive sources; see `THIRD_PARTY_NOTICES.md` for what this skill borrows and under which license.

## Files

- `gates/code_rigor.py` — the checker (stdlib only, read-only).
- `tests/test_code_rigor.py` — 97 unit tests. `python3 -m unittest discover -s tests`.
- `evals/` — before/after fixtures, `run_eval.py` (7 errors → 0), `trigger_check.py` (12/12).
- `tools/jev-router/` — TypeScript strict candidate router (zero runtime deps) + compiled `dist/` + 31 tests.
- `schemas/decision_ledger.schema.json` — JSON Schema for jev-router ledger records.
- `references/classics.md` — 8-pillar reading list with verified DOIs/ISBNs.
- `references/ko.md` — Korean summary (optional companion).
- `THIRD_PARTY_NOTICES.md` — attribution for adopted ideas (MIT/CC0) and idea-only sources.

## License

MIT. See `LICENSE`.
