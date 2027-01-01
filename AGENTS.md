# AGENTS.md — code-rigor thin router

Public, MIT-licensed repo. Read this first, then only the file your task needs.
`README.md` and `CONTRIBUTING.md` own the rules; this file only points at them.

## Where things are
- What it is, gate catalogue (G1–G8), usage, CI snippet: `README.md`; contribution rules: `CONTRIBUTING.md`.
- Gate code (stdlib only, read-only): `gates/code_rigor.py`, `gates/tree_entropy.py`; thresholds are data (`--config thresholds.json`).
- Portable skill: `skills/code-rigor/SKILL.md` (+ `references/classics.md`, `references/ko.md`).
- Tests/fixtures: `tests/test_code_rigor.py`, `tests/test_code_xray.py`, `tests/fixtures/g8/`, `evals/`.
- Tools: `tools/jev-router/` (TypeScript strict, compiled `dist/` committed), `tools/code_xray/` (deterministic code map + benchmark).
- Attribution: `THIRD_PARTY_NOTICES.md`; changes: `CHANGELOG.md`.

## Verify (local)
```sh
python3 -m unittest discover -s tests                  # 161 cases
python3 evals/run_eval.py
python3 evals/trigger_check.py
python3 gates/code_rigor.py selftest
python3 gates/code_rigor.py check gates/code_rigor.py  # dogfood: 0 errors (6 warnings ok)
cd tools/jev-router && npm install && npm test         # Node 18+, 31 tests
```
All six must pass; the dogfood run may print warnings, never errors.

## Rules (do not break)
- `gates/` stays Python 3.10+ stdlib-only, read-only and offline; `tools/jev-router` has zero runtime dependencies (devDependencies only).
- If you edit `tools/jev-router/src/`, rebuild and commit `tools/jev-router/dist/` in the same change.
- One gate per PR; every gate needs a classic citation, a failing fixture, a clean fixture and unit tests. Threshold changes need a measured before/after. `evals/cases/trigger.json` changes only when the skill description changes.
- Never suppress a gate by weakening a contract or exception handler; prefer a principled bound over a special case; an inline `ignore[GATE]` covers that loop chain only.
- Adopting an idea/schema needs a `THIRD_PARTY_NOTICES.md` entry (URL, SPDX, what was adopted/copied); never copy code from non-permissive sources.
- English first; the Korean summary lives in `skills/code-rigor/references/ko.md`.
- Commits: author = committer `WhoSia <71053804+WhoSia@users.noreply.github.com>`, no AI trailers, `main` direct, no force-push, small atomic commits.
- Public repo: no personal paths, names, hostnames or secrets.

## Anti-Drift & Lean Context (H33)
- Pin at start (immutable across compactions): write 3–5 lines once — `GOAL` (exact user outcome), `KEEP/BAN` (hard constraints & exact IDs/terms), `VERIFY` (done criteria) — never paraphrase from summary memory; re-read the pinned block after any compaction/long gap.
- Log short, pointer-first: ≤1 line per step (`fact + ID/path/commit/hash + delta`); no prose recaps, pasted outputs, or stacked history (details live in Git/Drive/receipt).
- Read lean, preserve essence: load JSON/TOC/targeted diffs before full files; never trim hard constraints, exact numbers, or user prohibitions to save tokens.
