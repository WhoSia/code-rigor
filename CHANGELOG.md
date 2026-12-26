# Changelog

All notable changes to code-rigor are recorded here. The format follows Keep a Changelog; versions use SemVer.

## [0.2.0] — 2026-12-26

### Added

- **jev-router** (`tools/jev-router/`): a deterministic, zero-token, zero-runtime-dependency candidate router written in TypeScript (strict) with the compiled `dist/` committed so the CLI runs on plain Node 18+.
  - Fixed M8 order: P0 non-compensable gate (`BLOCK → DROP`, `CHECK → REVIEW` locked) → Pareto non-dominated set → minimax regret (`LOW < 0.20`, `MED < 0.40`, `HIGH ≥ 0.40`) → Pruning-First cap (`--max-active`, default 3) → M37 three-role court (missing designer / skeptical / auditor evidence demotes `EXECUTE → REVIEW`).
  - Null axis values are preserved as incomparable; they are never coerced to 0, and the regret of a candidate with a null axis is `null`.
  - Any single weighted-sum score field (`score`, `weighted_score`, `total_score`, `composite_score`, `weighted_sum`, ...) anywhere in the input is rejected (exit 2).
  - CLI `jev-router route <file|-> [--format compact|json] [--max-active N] [--low F] [--high F] [--policy-version S] [--decided-on YYYY-MM-DD]`; module export `routeCandidates` / `route`; 31 tests (`node --test`).
- `schemas/decision_ledger.schema.json`: JSON Schema for jev-router ledger records (LIRA/JEV 4-axis, M8 route order, M37 roles, forbidden single-score fields, alias names documented).
- Rust (`.rs`) regression tests pinning brace-language coverage: nested errors, constant range and const-array grids, single-line loops, inline ignore on an outer loop header.
- Inline ignore comments are now matched on the finding line **or any loop-header line of the flagged loop chain** (a comment on an outer loop silences the finding reported on the inner loop line; still only that gate id; the helper lines are not serialized into JSON reports).
- `constant_loop_max` config threshold (default 64): the largest constant iterable that still counts as a small constant.

### Fixed

- **Directory mode skipped `.mjs`, `.cjs`, `.mts` and `.cts` files.** `DEFAULT_CONFIG.extensions` lacked the module-extension family, so such files were silently omitted unless passed explicitly.
- **Single-line loop bodies leaked brace depth.** `for (...) { ... }` on one line added +1 depth for every later line in a brace-language file. The brace scanner now tracks a frame per block in order, handles strings and comments, and supports multi-line headers.
- **Fixed constant grids and O(V+E) adjacency walks were reported as O(n²).** Python and brace-language G1 now exclude loops over small constant iterables (literal tuple/list/set/dict, `range(literal)`, module or local constants, `const` arrays/objects, Rust `0..N` ranges) and loops over an element bound by an enclosing loop (`for row in rows: for cell in row:`). Nested scans over the same or another input-sized collection still error.
- Empty `catch` blocks are now detected across multiple lines and every occurrence is reported.
- Strings containing `//` or braces no longer confuse brace-language scanning.

### Changed

- `python3 gates/code_rigor.py check gates/code_rigor.py` dogfood: 0 errors, 7 warnings (G7 only).
- Unit test suite: 60 → 97 tests in `tests/test_code_rigor.py`.
- Skill and README updated for v0.2.0 (jev-router section, suppression scope, extension list, thresholds).

## [0.1.0] — 2026-12-26

### Added

- Seven deterministic, zero-token gates (`G1_NESTED_SCAN` … `G7_COMPLEXITY_BUDGET`) with classic CS citations and one-line fixes (`gates/code_rigor.py`, stdlib only, read-only).
- Portable Agent Skill (`skills/code-rigor/SKILL.md`) with verified reading list (`references/classics.md`) and Korean companion summary (`references/ko.md`).
- JSON Schema for reports (`schemas/gate_report.schema.json`), 60 unit tests, before/after eval fixtures, lexical trigger check (12/12), MCP-Hub adapter specification.
- MIT LICENSE, THIRD_PARTY_NOTICES, CONTRIBUTING.
