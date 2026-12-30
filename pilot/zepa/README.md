# Zepa — G5 secret-literal starter check

A Zepa 2.14.0 project that ports the starter rule of `G5_SECRET_OR_UNSAFE`: a hard-coded
credential literal has a known provider prefix and is at least 16 characters long.

## Files

- `zepa.toml` — project `code_rigor_secret_gate`, main `src/main.zp`
- `src/main.zp` — `has_secret_prefix`, `is_secret_literal`, `scan_literal` (0 pass / 1 finding)
  and a demo that flags one `API_KEY` literal
- `tests/main_test.zp` — 4 tests (prefix+length, `ghp_`, exactly 16 chars, 15 chars)

## What was run (2026-12-30, Linux x86_64)

Toolchain: `zepa 2.14.0 (native)` (release asset `zepa-2.14.0-linux-x86_64.tar.gz`,
SHA-256 verified against the release `.sha256`).

```text
$ zepa check .           # valid Zepa project: code_rigor_secret_gate 0.1.0 (main: src/main.zp)
$ zepa check --json .    # {"ok":true,"schema":"zepa.check","schema_version":1,"diagnostics":[],...}
$ zepa run src/main.zp
G5_SECRET_OR_UNSAFE: hard-coded secret-like literal assigned to API_KEY
0
0
exit code: 1
$ zepa test .            # all tests passed / ok ./tests/main_test.zp / 1 passed; 0 failed
$ zepa fmt --check src/main.zp   # fmt ok
```

## Limits

- `tests/main_test.zp` follows the template's self-contained style (`zepa new --template hello`):
  the helper functions are re-declared in the test file instead of imported.
- The check is a prefix + length heuristic, not the Python gate's full literal rule.
