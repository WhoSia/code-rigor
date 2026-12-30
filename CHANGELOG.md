# Changelog

All notable changes to code-rigor are recorded here. The format follows Keep a Changelog; versions use SemVer.

## [Unreleased]

### Added

- **`slop_gate` v1.2.1** (`slop_gate/`, bundled prose gate, stdlib only, read-only):
  - Seven ATLAS §5 T1 deterministic rules, all **warn-only with no auto-fix**: `ko_em_dash_density` (<500 non-space chars per `—`, headings/tables/quotes/code excluded), `ko_long_sentence_deficit` (100+ char sentences <4% in paper), `ko_comma_density` (≥42/1k chars AND ≥36% sentences, quotes/number commas excluded), `ko_discourse_opener_tick` (문두 `그다음`·`첫 번째는`·`~하는 이유가 여기 있다`·`~하는 편이 낫다`·`~인 셈이다`, ≥2 per item), `ko_paper_excess_verb` (`시사하*` ≥2 · `강조하*` ≥3, paper, quotes excluded), `en_slop_phrase` (Antislop top 40 phrases + top 20 words, ≥2 per 1,000 words), `en_contrastive_struct` (It's not X it's Y · Not just X but Y · worth noting · it could be argued · enthusiasm markers, ≥2 per document).
  - Three evidence anchors: `ko_trans_through`/`ko_trans_daehae` warn only on ≥3 hits in one paper paragraph (`paper_para_density`, counter-evidence im-not-ai · 최유숙 2023 · 오미형 2015); `ko_ai_sisa` keeps error + `skip_quotes` (N-10 · N-34); `ko_trans_double` anchored on 국립국어원·김순영 2012.
  - New draft profile `--mode shorts`: `shorts_same_ending_run` (4+ same formal ending), `shorts_spoken_mix` (spoken endings 1/4–1/3), `shorts_abbrev_spelling` (`K_A`, `ETC`), `shorts_forecast_preview` (error), `shorts_amazing` / `shorts_forced_casual` (error); `ko_flatness` and `ko_conclusion_buried` disabled.
  - `--mode novel` v2: `en_slop_phrase`, `en_contrastive_struct`, `ko_em_dash_density` (warn) and narrative flattening metrics `narrative_affect_width`, `narrative_transition_uniform`, `narrative_opening_uniform`.
  - `slop_gate/verify_gates.py`: single-pass revision cap (1 pass; 2nd only with new evidence + different model-family judge — arXiv:2612.40127), 8 semantic-marker diff (negation/deontic/possibility/supposition/schedule/still/confirmation/completion; drop=error, add=warn), over-edit check (≥30% change on ≥150-char sentence = warn; ≥50% whole-text = error).
  - `slop_gate/sources_registry.json`: self-contained registry (34 sources with canonical URLs, rule→source map, clean-room statement) so no external ATLAS file is needed.
  - Files: `slop_gate/slop_gate.py`, `rules_kr_en.json` (1.2.1), `flattening_signals.py`, `slop_lint_v1.py` (vendored v1.1.0 helper, unmodified), `verify_gates.py`, `sources_registry.json`, `README.md`; `skills/code-rigor/references/slop_gate.md`; `tests/test_slop_gate.py` (40 tests) and `tests/fixtures/slop/` (human golden 현진건 1924 · Emerson 1841, clean and slop fixtures).
  - The blocked `slop_gate v1.2` draft (542-term `terms_ko`, `AST-*` 42 items, B1–B4) is untouched and not included.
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

### Unchanged

- `check` (G1–G7) behaviour and all 97 pre-existing tests; `selftest` now also asserts G8 fires on a 16-entry flat root.
- Full suite: 168 tests (`tests/test_code_rigor.py` 128 + `tests/test_slop_gate.py` 40); human golden-set regression errors=0; `evals/run_eval.py` PASS; `evals/trigger_check.py` 12/12; `gates/code_rigor.py check gates/` 0 errors, 7 warnings (G7 only).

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
