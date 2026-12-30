# Bend 2 — gate verdict as laws and proofs

`gate.bend` implements the CLI exit-code contract of `gates/code_rigor.py` as a pure
function `gate_verdict(errors, warnings, strict) -> GateVerdict`. `LAWS.bend` states the
four laws a human would pin down; `PROOF.bend` proves them.

## Files

- `gate.bend` — the implementation plus a runnable `main` (one warning, non-strict → `GatePass{}`)
- `LAWS.bend` — the four laws (`errors_fail`, `clean_pass`, `warnings_pass_unless_strict`, `strict_warning_fails`)
- `PROOF.bend` — the matching proof defs (`Laws.<name>`), each closed by computation

## What was run (2026-12-30, Linux x86_64)

Toolchain: `bend 2.0.41` (release asset `bend-2.0.41-linux-x64.tar.gz`, SHA-256 verified).

```text
$ bend version
bend 2.0.41

$ bend gate.bend
GatePass{}

$ bend PROOF.bend
ALL PROOFS CHECK
Use --verdict for mathematical validity.
```

## Limits

- `bend PROOF.bend --verdict` (second, independently proved kernel) needs Lean v4.34.0
  (elan toolchain `leanprover/lean4:v4.34.0`); Lean was not installed in the pilot
  sandbox, so the verdict step is **not** verified here.
- The laws are definitional: each proof is `{==}`, because `gate_verdict` reduces on a
  successor argument. No induction is exercised in this pilot.
