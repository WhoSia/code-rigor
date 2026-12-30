# Truss — complexity-budget contract and exit-code proof

A dependency-free Truss 1.0.0 package whose functions carry `requires` / `ensures` /
`terminates` clauses that the checker proves for every admitted input, tied to
`G7_COMPLEXITY_BUDGET` (a 50-line function budget) and the gate exit-code contract.

## Files

- `package.truss` — `package "code_rigor_gate" {}`
- `main.truss` — `budget_headroom(limit, used)` with `requires used <= limit`,
  `ensures result == limit - used`, `terminates`; `gate_exit(errors, warnings, strict)`
  with `ensures result <= 1` and `terminates`; a `main` with `proof { assert left == 32 }`
  and three runtime checks of `gate_exit`
- `package.lock` — lock for `aarch64-apple-darwin` and `x86_64-unknown-linux-gnu`
- `.gitignore` — `build/`

## What was run (2026-12-30, Linux x86_64)

No prebuilt Truss binary exists in the release list, so the Rust bootstrap compiler was
built from source: `rustc 1.101.0` (rustup, minimal profile, isolated prefix) +
`cargo build --locked --offline --manifest-path bootstrap/Cargo.toml --bin truss`
(dev profile, `OPT_LEVEL=0`, `CODEGEN_UNITS=256`, `DEBUG=0` — the sandbox caps
`RLIMIT_DATA` at 2 GB and the default release build runs LLVM out of memory).

```text
$ truss --version
truss 1.0.0
$ truss lock --offline --target x86_64-unknown-linux-gnu .
$ truss check .          # exit 0, no diagnostics
$ truss build . -o /tmp/trussgate_bin
truss: native linking requires an arm64 macOS host   # exit 1
```

Negative check: mutating `proof { assert left == 32 }` to `assert left == 33` makes
`truss check .` fail with
`truss: source verification failed: main: proof assertion is not established on every reachable path`.

## Limits

- **Check-only**: the bootstrap compiler on this Linux x86-64 host cannot link native
  executables (`native linking requires an arm64 macOS host`), so `main` was never run.
  The upstream docs also note Linux amd64 qualification is still open.
- The full `tools/install-truss.sh` flow (self-hosted compiler, proof replay, fixed
  point) was not run: it needs a release-profile Cargo build, which exceeds this
  sandbox's 2 GB data limit.
