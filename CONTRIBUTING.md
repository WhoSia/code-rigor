# Contributing to code-rigor

Thanks for helping make coding agents more rigorous.

## Gate changes

- One gate per pull request.
- Every gate needs: a classic citation, a failing fixture, a clean fixture, and unit tests in `tests/test_code_rigor.py`.
- Update `evals/cases/trigger.json` only when the skill description changes.
- Threshold changes need a measured before/after, shown in the PR description.

## Before you open a PR

```bash
python3 -m unittest discover -s tests
python3 evals/run_eval.py
python3 evals/trigger_check.py
python3 gates/code_rigor.py check gates/code_rigor.py
```

All four commands must pass with exit code 0 (the dogfood run may print warnings, never errors).

## Attribution

If your change adopts an idea, schema or structure from another project, add an entry to `THIRD_PARTY_NOTICES.md` with the project URL, SPDX license, what was adopted and what (if anything) was copied. Pull requests that adopt an idea without an entry will be rejected. Do not copy code from non-permissive sources.

## Style

- English first; the Korean summary lives in `skills/code-rigor/references/ko.md`.
- Keep `gates/code_rigor.py` stdlib-only, read-only and offline.
- Never suppress a gate by weakening a contract or exception handler.
