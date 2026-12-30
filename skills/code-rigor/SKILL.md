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

A deterministic, zero-token **CS fundamentals gate** for AI coding work. It turns eight pillars of classic computer science into 8 executable gates (source gates `G1`–`G7` plus the directory/archive tree gate `G8_TREE_ENTROPY`) with line-level findings, a one-line fix, and the primary source that justifies the rule. Rules live in code (`gates/code_rigor.py`, `gates/tree_entropy.py`), not in a prompt you have to repeat; the failing line's `FIX:` is the only instruction you need at that moment.

**When to use:** before committing or reviewing code; whenever you write loops, SQL, regex, exception handlers, secrets/config, or refactor; whenever a request sounds like "make it work quickly".
**When not to use:** design-only sketching with no code, or repos whose linter already enforces this (do not double-report). For prose there is a separate bundled gate: `python3 slop_gate/slop_gate.py <file> --mode paper|novel|email|shorts` (see `references/slop_gate.md`).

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
   python3 gates/code_rigor.py check-tree <dir|manifest.json> # G8_TREE_ENTROPY (layout / scan dedup)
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
| `G8_TREE_ENTROPY` | `check-tree` only: root fan-out >15; no entry point; 2+ archive buckets; NFD names; case collisions; duplicate filenames; same-page/similar-title different-md5 scan candidates (manifest) | error / warning | 00-90 buckets; 00_INDEX.md; single 90_ARCHIVE; NFC rename; cross-check page_count + perceptual_hash + sample_ocr_digest |

Thresholds are data: override with `--config thresholds.json` (`max_function_lines`, `max_nesting_depth`, `max_params`, `loop_depth_error`, `min_secret_length`, `brief_limit`, `text_limit`, `constant_loop_max`, `max_fanout`, `tree_title_similarity`). Directory mode scans `.py .sql .js .jsx .mjs .cjs .ts .tsx .mts .cts .go .rs .java .kt .rb .c .h .cpp .hpp .cs .sh`.

## G8_TREE_ENTROPY — directory/archive tree gate (`check-tree`)

`check` reads source code; `check-tree` reads a **directory or tree JSON manifest** and checks its layout:

```bash
python3 gates/code_rigor.py check-tree labs/KSGT/                # walk a directory (read-only)
python3 gates/code_rigor.py check-tree tree_manifest.json       # manifest: page_count/md5 metadata
python3 gates/code_rigor.py check-tree --manifest tree.json --format json --strict
python3 gates/code_rigor.py check-tree labs/C3X/ --max-fanout 12
```

Exit `0` clean, `1` errors (or warnings under `--strict`), `2` usage/IO. Findings follow the same contract (`file:line SEVERITY GATE: message` + `FIX:` + `classic` + `NEXT:`), with `line` = 1 because a path has no line.

| Sub-check | Severity | Fires on | Fix |
|---|---|---|---|
| `root_fanout` | error | root has > `max_fanout` (default 15) top-level entries — flat sprawl makes lookup O(n) | group into the 00-90 buckets; older material under `90_ARCHIVE/{YYYY or version}` |
| `missing_entry` | error | no `00_INDEX.*`, `README.*` or `00_START_HERE.*` at the root | add `00_INDEX.md` linking every bucket |
| `dup_archive` | error | two or more sibling archive buckets at the root (`80_ARCHIVE` + `90_OLD_ARCHIVE`, …) | keep one `90_ARCHIVE`; nest older buckets inside it |
| `nfd_drift` | error | a path component is stored as NFD Jamo (`unicodedata.normalize('NFC', name) != name`) | rename to the NFC spelling, then re-sync the index |
| `name_collision` | error | two names in **one** directory collapse to the same NFC+casefold key (`Report.pdf` vs `report.pdf`) | rename so the keys differ; never rely on letter case |
| `dup_filename` | warning | the same NFC+casefold basename appears in >1 directory (canonical `README`/`00_INDEX` names excluded) | keep one canonical copy; rename by date/version/source, index by md5 |
| `scan_dup_candidate` | warning | manifest metadata: different `md5` but the same `page_count` or a similar title | **do not dedup or delete yet**: cross-check `page_count` + `perceptual_hash` (dHash/pHash) + `sample_ocr_digest`; all three equal → same scan, otherwise keep both |

### 00-90 lab tree spec (data-structure-shaped directory)

A lab folder is a **B-tree node**, not a pile: at most 15 children per directory, one canonical entry point, one archive.

```text
LAB/
├── 00_INDEX.md            # canonical entry point: links the buckets, states owner + updated date
├── 01_ACTIVE/             # current work (dated sub-buckets when needed: 01_ACTIVE/2026-12/)
├── 02_EVIDENCE/           # notes, extracted data, review evidence
├── 03_DATA_IMMUTABLE/     # raw/manifest data; never edited in place (md5 in manifest)
└── 90_ARCHIVE/            # ONLY archive bucket; older buckets nest by year/version (90_ARCHIVE/2025/)
```

- **One entry point** at the root: `00_INDEX.md` (preferred), `README.md` or `00_START_HERE.md`.
- **One archive**: superseded versions go to `90_ARCHIVE/{YYYY or version}`, never to a second sibling `*_ARCHIVE` folder.
- **Fan-out <= 15** (`max_fanout`): an index node wider than that is a linear scan; split into a bucket and update `00_INDEX.md`.
- **Names in NFC**: macOS/Drive sometimes stores Hangul as NFD Jamo (`미적`) — the same visual name, different bytes. `nfd_drift` reports it; rename to NFC before the split becomes two rows.
- **Metadata manifests** keep scan-duplicate checks deterministic without opening files:

```json
{"entries": [
  {"path": "00_INDEX.md", "type": "file"},
  {"path": "02_EVIDENCE/answer_key.pdf", "type": "file",
   "md5": "aaaa0000…", "page_count": 12, "title": "Answer key",
   "perceptual_hash": "dhash:…", "sample_ocr_digest": "sha256:…"}
]}
```

A nested `{"tree": {"name": "LAB", "children": [...]}}` shape is also accepted. Pairs whose `perceptual_hash` **and** `sample_ocr_digest` both differ are proven different documents and are not flagged.

## Feedback-based harness strengthening loop

Every field failure ends as a deterministic rule, not a reminder:

1. **Observe the failure** — record the concrete case (file names, hashes, ids) before touching anything.
2. **Add a deterministic gate + test** — encode the failure as a zero-token check (a new sub-check or gate) with a failing fixture and a clean fixture, then run the gate and the tests together. Examples from the field that are now in this skill: different scans of the same document must not be deduped by md5 alone (→ `scan_dup_candidate` + the 3-way cross-check in `FIX:`); Drive moves must be preceded by an inbound-reference check by file ID, not by name (RITHM 2.9 rename incident); NFD Hangul names are a byte-level split (→ `nfd_drift`).
3. **Reuse the zero-token path** — write down the path that cost nothing (e.g. a public `/preview.do` → `/view/acpt/*.pdf` download route, or a manifest already produced) next to its evidence so the next run reuses it instead of paying for discovery again. A failure that is not encoded stays a failure; a fix that is not recorded is paid for twice.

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
- Do not deduplicate or delete documents on `md5`/title alone when a different scan may be the same document: cross-check `page_count` + `perceptual_hash` + `sample_ocr_digest` first (`G8_TREE_ENTROPY` `FIX:`).
- Do not move or rename an indexed file before checking its inbound references by ID (not by name); a rename that ignores references breaks every link silently.
- Never store new names in NFD; normalize to NFC before writing to disk.
- Do not use regex to parse nested delimiters (HTML/JSON/code blocks).
- Do not hard-code secrets or personal paths, not even "temporarily".
- Do not claim completion without a passing gate run **and** a passing test.
- Do not copy code from non-permissive sources; see `THIRD_PARTY_NOTICES.md` for what this skill borrows and under which license.

## Files

- `gates/code_rigor.py` — the checker for G1–G7 plus CLI dispatch (`check`, `check-tree`, `list`, `selftest`); stdlib only, read-only.
- `gates/tree_entropy.py` — G8_TREE_ENTROPY (`check-tree`): directory walk, tree manifest parser, layout/scan-dedup checks.
- `slop_gate/` — **v1.2.1 prose gate** (bundled): `slop_gate.py` (CLI, `--mode paper|novel|email|shorts`), `rules_kr_en.json` (rule data 1.2.1), `flattening_signals.py` (v1.1.0 humanize + v1.2.1 metrics), `verify_gates.py` (single-pass revision cap + 8 semantic-marker diff + 30% over-edit), `sources_registry.json` (34 sources with canonical URLs), `README.md`.
- `tests/test_slop_gate.py` — 40 unit tests for slop_gate v1.2.1 + `tests/fixtures/slop/` (human golden, clean, slop fixtures).
- `references/slop_gate.md` — v1.2.1 rule table with thresholds and canonical source URLs.
- `tests/test_code_rigor.py` — 128 unit tests (+ 40 in `tests/test_slop_gate.py` = 168). `python3 -m unittest discover -s tests`.
- `tests/fixtures/g8/` — messy and clean tree manifests (`lab_messy.json` = 5 errors + 3 warnings, `lab_clean.json` = 0 findings).
- `evals/` — before/after fixtures, `run_eval.py` (7 errors → 0), `trigger_check.py` (12/12).
- `tools/jev-router/` — TypeScript strict candidate router (zero runtime deps) + compiled `dist/` + 31 tests.
- `schemas/decision_ledger.schema.json` — JSON Schema for jev-router ledger records (report schema: `schemas/gate_report.schema.json`, includes `G8_TREE_ENTROPY`).
- `references/classics.md` — 8-pillar reading list with verified DOIs/ISBNs.
- `references/ko.md` — Korean summary (optional companion).
- `THIRD_PARTY_NOTICES.md` — attribution for adopted ideas (MIT/CC0) and idea-only sources.

## License

MIT. See `LICENSE`.
