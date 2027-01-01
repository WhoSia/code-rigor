# Changelog

All notable changes to code-rigor are recorded here. The format follows Keep a Changelog; versions use SemVer.

## [Unreleased]

### Added

- **`G8_TREE_ENTROPY`** — directory/archive layout gate behind a new `check-tree <dir|manifest.json>` subcommand (`gates/tree_entropy.py`, stdlib only, read-only):
  - `root_fanout` (error): top-level entries > `max_fanout` (default 15 — a B-tree node budget).
  - `missing_entry` (error): no canonical `00_INDEX` / `README` / `00_START_HERE` at the root.
  - `dup_archive` (error): two or more sibling archive buckets at the root (`80_ARCHIVE` + `90_OLD_ARCHIVE`).
  - `nfd_drift` (error): path component stored as NFD Jamo instead of NFC.
  - `name_collision` (error, same directory) and `dup_filename` (warning, across directories) on the NFC+casefold-normalized basename.
  - `scan_dup_candidate` (warning, manifest metadata): different `md5` but the same `page_count` or a similar title — `FIX:` prescribes the cross-check `page_count` + `perceptual_hash` (dHash/pHash) + `sample_ocr_digest` before any dedup; pairs whose phash and OCR digest both differ are not flagged.
- Tree JSON manifests: flat `{"entries": [...]}` or nested `{"tree": {"name": …, "children": [...]}}`; any metadata key other than path/name/type/kind/children (md5, page_count, title, perceptual_hash, sample_ocr_digest, …) is carried into the scan-duplicate check.
- `--manifest FILE`, `--format text|json|agents`, `--brief`, `--strict`, `--max-fanout N`, `--config FILE` on `check-tree`; config thresholds `max_fanout` (15) and `tree_title_similarity` (0.85); `schemas/gate_report.schema.json` enum adds `G8_TREE_ENTROPY`.
- Tests: 97 → 128 (`tests/test_code_rigor.py`), fixtures `tests/fixtures/g8/lab_messy.json` (5 errors + 3 warnings) and `lab_clean.json` (0 findings).
- Docs: `G8_TREE_ENTROPY` usage, the 00-90 lab tree spec (`00_INDEX / 01_ACTIVE / 02_EVIDENCE / 03_DATA_IMMUTABLE / 90_ARCHIVE`, fan-out <= 15), and the feedback-based harness strengthening loop (observe failure → add deterministic gate/test → reuse zero-token path) in `skills/code-rigor/SKILL.md`, `README.md` and `skills/code-rigor/references/ko.md`.

### Fixed

- **G4 flagged prose strings as unscoped SQL.** `"Cannot delete from a read-only cache"` matched `\b(DELETE|UPDATE)\b` anywhere in the literal; the destructive keyword must now open a statement (string start or after `;`), so prose is ignored while `DELETE FROM users` and `SELECT 1; DELETE FROM users` still error.
- **G5 missed hard-coded secrets assigned to attributes or string subscripts.** `self.api_key = "..."` and `cfg["api_key"] = "..."` were invisible because only plain `Name` targets were checked; attribute names and constant string keys are now matched against the secret-name pattern.
- **G1 warned on membership tests over module-level set/dict constants.** A module-level `ALLOWED = {"a", "b"}` used as `x in ALLOWED` inside a function is an O(1) lookup, but only function-local/set-annotated names were recognized; module-level set/dict bindings now count (unless shadowed by a local), while module-level lists still warn.
- Tests: `tests/test_code_rigor.py` 144 → 152 (169 with the 17 `tests/test_code_xray.py` cases); dogfood stays 0 errors, 6 warnings.

- **G7 counted an `if/elif/.../else` ladder as 5+ nesting levels.** `elif` is parsed as a lone `If` in the parent `If`'s `orelse`; that sibling branch now keeps the parent's depth, so ordinary dispatch chains stop warning while `if`s nested inside a branch body still raise the depth. Dogfood of `gates/` drops 7 → 6 warnings.
- **G7 emitted duplicate findings for nested functions.** `visit_function` recursed into every descendant found by `ast.walk` and so visited a function once per ancestor path (exponential for deeper nesting); each function node is now visited once.
- **G1 missed loops inside Python `match` case bodies.** The explicit nesting walk pushed `body`/`orelse`/`finalbody` and exception-handler bodies only; `match` case bodies are now pushed at the match's own depth (a case is a branch, not a loop).
- **G4 matched SQL keywords as `" WHERE "` / `" FROM "` / `" SET "` (single spaces).** A multi-line SQL string whose `WHERE` sat on the next line was a false error, and a multi-line `SELECT *` was missed. Keyword checks now use `\b` word boundaries with trailing whitespace (`\bWHERE\b`, `\b(FROM|SET)\s+`, `\bFROM\s+`); the `.sql` file gate splits the file into `;`-terminated statements (`--` comments dropped) and reports at the statement's first line.
- **G5 flagged `regex.exec(str)` in JS/TS as a dynamic eval error.** In JS-family files a member `.exec(` call is the `RegExp` method and is skipped; bare `eval`/`exec`, the literal-`eval` exclusion, and `.exec(` in other brace languages (e.g. Java `Runtime.exec`) still fire.
- Tests: `tests/test_code_rigor.py` 128 → 144 (161 with the 17 `tests/test_code_xray.py` cases).

### Unchanged

- `check` keeps the same seven gates and thresholds (G8 ships only behind `check-tree`); all 97 v0.2.0 tests still pass unchanged (the Fixed entries above add regression tests only); `selftest` now also asserts G8 fires on a 16-entry flat root.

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
