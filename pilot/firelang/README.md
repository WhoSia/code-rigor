# Firelang — gate exit code with checked contracts

A Fire 0.0.3.15 package whose `exit_code(errors, warnings, strict)` carries an `ensures`
postcondition and is pinned by four theorems, mirroring the gate's exit-code contract
(0 clean, 1 errors or strict warnings).

## Files

- `fire.toml`, `src/main.fire` — `exit_code` with `ensures result <= 1`, plus a `main` that prints `1`
- `tests/main.fire` — four `theorem … := by decide` claims:
  any error fails; clean passes; warnings pass unless strict; strict warnings fail

## What was run (2026-12-30, Linux x86_64)

Toolchain: `fire 0.0.3.15` (release asset `fire-0.0.3.15-linux-x64.tar.gz`, SHA-256
verified against the release `SHA256SUMS`).

```text
$ fire --version
fire 0.0.3.15
$ fire check        # checked src/main.fire
$ fire test         # testing src/main.fire / testing tests/main.fire / tests passed
$ fire run          # 1
```

The sandbox had no system C linker, so `fire run` used portable Zig 0.17.1 as `cc`/`ld`
(plus a tiny ELF `nm -u` shim). Fire's own proof checker and Z3 are bundled in the kit.

Negative check: adding a false theorem (`w > 0 → exit_code(0, w, true) = 0`) makes
`fire test` fail with `broken: wrong_claim … w = 1` — the checker is not vacuous.

## Limits

- `fire lint` (portable Python/Z3 checker) was not part of the verification; its rule
  set targets Python-style scalars, not this file.
- Proofs are `by decide` over the small finite decision tree; no inductive theorem.
