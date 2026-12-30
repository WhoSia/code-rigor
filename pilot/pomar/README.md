# Pomar — G8 root fan-out boundary

`tree_gate.pmr` ports the root fan-out rule of `G8_TREE_ENTROPY`
(`gates/tree_entropy.py`, default `max_fanout = 15`) to Pomar 0.2.0, with `_test.pmr`
tests for the boundary.

## Files

- `tree_gate.pmr` — `MAX_FANOUT = 15`, `root_fanout_exit(entries)` (0 pass / 1 finding),
  `root_fanout_message(entries)`, and a `main` that walks four sample roots
- `tree_gate_test.pmr` — 4 tests: 0 passes, 15 passes, 16 fails, 90 fails

## What was run (2026-12-30, Linux x86_64)

Toolchain: `pomar 0.2.0` (release asset `pomar-0.2.0-linux-x64.tar.gz`, SHA-256 verified
against the release `SHA256SUMS.txt`).

```text
$ pomar check .                 # exit 0 (no diagnostics)
$ pomar run tree_gate.pmr --release
root[0] entries=3 -> clean (exit 0)
root[1] entries=15 -> clean (exit 0)
root[2] entries=16 -> G8_TREE_ENTROPY root_fanout (exit 1)
root[3] entries=40 -> G8_TREE_ENTROPY root_fanout (exit 1)
failing roots: 2
$ pomar test . --release        # 4 passed, 0 failed
```

## Limits

- The sandbox had no system `cc`; programs were linked with Zig 0.17.1 (`zig cc`).
- The **debug** build (without `--release`) aborts at start-up in this sandbox with
  `panic: cannot reserve debug pointer records` (also with `--cc`); the `--release`
  build is the verified path here. This looks like a linker/runtime interaction in the
  sandbox rather than a compiler error: `pomar check` is clean and the same program
  runs with `--release`.
