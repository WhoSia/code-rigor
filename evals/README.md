# evals — three-tier evaluation

| Tier | What it checks | Cost | Run |
|---|---|---|---|
| 1. Structure | frontmatter (`name`, `description`, `license`), required sections, line budget, reference links | 0 | `tests/test_code_rigor.py` and `python3 evals/run_eval.py` |
| 2. Trigger | whether `description` covers user vocabulary (positive prompts) and does not collide with other skills (negative prompts) | 0 | `evals/cases/trigger.json` (local TF-IDF approximation) via `python3 evals/trigger_check.py` |
| 3. Behavior (before/after) | whether gate findings actually separate a "vibe" draft from a "CS-crafted" draft of the same feature | 0 | `python3 evals/run_eval.py` |

## Before/after measurement (2026-12-26)

```text
| fixture | errors | warnings | gates hit | exit |
| bad_vibe.py (before) | 7 | 5 | G1,G2,G3,G4,G5,G6 | 1 |
| clean_cs.py (after)  | 0 | 0 | —                  | 0 |
```

- `fixtures/bad_vibe.py` — nested loops, membership test and string `+=` inside a loop, `except: pass`, f-string SQL, DELETE without WHERE, `SELECT *`, hard-coded API key, absolute path, `verify=False`, `(a+)+$`, missing contracts.
- `fixtures/clean_cs.py` — the same intent rewritten contract-first: docstring pre/postconditions, `seen: set`, dict lookup, parameterized SQL, env secrets, type hints.

## Attribution
The `evals.json` schema (`prompt` / `expectations[]`) and the three-tier eval structure follow **addyosmani/agent-skills (MIT)**. See `THIRD_PARTY_NOTICES.md` §1 for details.
