# pilot/ — AI agent language sidecars (2026-12-30)

One small, meaningful example per agent-first language, each tied to a `code-rigor`
gate or contract concern. Strictly additive: `gates/`, `evals/`, `tools/` and
`skills/` are untouched, and the repo's Python checks still pass. No push was made;
this branch is local until reviewed.

| Directory | Language (version) | code-rigor concern | Status |
| --- | --- | --- | --- |
| `bend/` | Bend 2.0.41 | gate exit-code contract as `LAWS.bend` + proof | **VERIFIED PROOF** (`bend PROOF.bend` → `ALL PROOFS CHECK`) |
| `firelang/` | Fire 0.0.3.15 | gate exit-code contract with `requires`/`ensures` + 4 theorems | **VERIFIED RUN** (check/test/run) |
| `pomar/` | Pomar 0.2.0 | G8 root fan-out boundary (`max_fanout = 15`) + tests | **VERIFIED RUN** (`--release`; debug build panics in sandbox) |
| `zepa/` | Zepa 2.14.0 (native) | G5 secret-literal starter check + test | **VERIFIED RUN** (check/run/test/fmt) |
| `jac/` | Jac 0.16.7 | G8 tree fan-out as an OSP graph walker | **VERIFIED RUN** (check/run) |
| `truss/` | Truss 1.0.0 | G7 budget headroom + exit-code `ensures`, statically proved | **CHECK-ONLY** (`truss check` passes; native build needs arm64 macOS) |

Skipped, with evidence: **Strata** (releases are macOS arm64 only; the compiler is
self-hosted and needs a seed binary plus clang/libLLVM; no license file) and
**Astra** (source not public; Linux binaries only through a private tester page).

Every run used an isolated toolchain under a temp prefix (no system installs), and
each `pilot/<lang>/README.md` records the exact version, commands and output.

## Regression check

```text
python3 -m unittest discover -s tests        # 128 tests, OK
python3 evals/run_eval.py                    # EVAL PASS
python3 evals/trigger_check.py               # 12/12
python3 gates/code_rigor.py check gates/code_rigor.py   # 0 errors, 7 warnings (unchanged)
```
