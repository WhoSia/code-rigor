# code_xray — empirical benchmark receipt (2026-12-30)

Tool: `tools/code_xray/code_xray.py` v1.0.0 · harness: `tools/code_xray/bench_empirical.py`
Environment: Linux, Python 3.12.16, git 2.47.3; repositories cloned `--depth 60` into a temporary directory (deleted after the run).

## Question

Does a deterministic static map (symbols → dependency/reference graph + git churn/co-change → personalized PageRank) actually locate the files a real commit changed, compared with naive baselines? And how much smaller is its output than the codebase it summarizes?

## Method (leak-free by construction)

1. Walk `git log --no-merges` newest first; select the **last 10 commits that change at least 2 code files** (`.py .rs .js .mjs .cjs .jsx .ts .tsx .mts .cts`). These 10 commits are **held out**.
2. History boundary `B` = parent of the oldest held-out commit. `code_xray` is built on the HEAD snapshot with `--history-rev B`: churn and temporal co-change see only commits reachable from `B`. Guard (asserted in the harness, `merge-base --is-ancestor`): 0 held-out commits are ancestors of `B`.
3. Query = commit subject (first line). Targets = code files changed by the commit (present in the HEAD snapshot, so newly added files are eligible for all three methods alike).
4. File universe = the code files indexed by `code_xray` (same for every method).
5. Metrics per commit: **Hit@k** = 1 if at least one target is in the top k; **Recall@k** = share of targets in the top k. Averaged over the 10 commits. Ranks are over the whole universe (175 files in VANE-Q, 276 in KSGT).

Methods:

| # | method | ranking |
|---|---|---|
| 1 | `code_xray` | query → IDF-weighted lexical seeds → personalized PageRank (alpha 0.85) over import + resolved-call + path-reference + co-change edges |
| 2 | `size` | naive baseline A: file byte size descending |
| 3 | `grep` | naive baseline B: distinct commit-subject terms matched as substrings (tie: occurrences, then path) |
| diag | `lexical_idf` | not a headline method: the same IDF seed scores as `code_xray`, sorted without graph propagation (isolates what the graph adds) |

## Repositories (held-out window)

| repo | HEAD | history boundary B | history commits used | held-out commits |
|---|---|---|---|---|
| WhoSia/VANE-Q (Python 149, Rust 26) | `2f72e2c02a4d` | `6bc58cd477c6` | 7 | 10 (2026-12-28 → 2026-12-30) |
| WhoSia/KSGT (JS 240, Python 36) | `e6069355adf8` | `959863243818` | 6 | 10 (2026-12-27 → 2026-12-30) |

## Size, compression, runtime

| metric | VANE-Q | KSGT |
|---|---|---|
| code files / lines / bytes | 175 / 19,174 / 868,615 | 276 / 17,528 / 1,110,970 |
| est. tokens (bytes/4) | 217,153 | 277,742 |
| symbols / fidelity | 1,465 · AST 149, structural-regex 26 | 1,026 · AST 36, structural-regex 240 |
| graph edges (import / call / ref / cochange) | 187 / 126 / 89 / 10 | 230 / 466 / 252 / 2 |
| code_xray table top-20 (bytes, est. tokens) | 2,284 B · 571 tok | 2,501 B · 625 tok |
| **compression vs codebase** | **380.3x bytes** | **444.2x bytes** |
| JSON top-20 (bytes) | 5,004 B (173.6x) | 5,652 B (196.6x) |
| index time (build, graph, history) | 506.8 ms | 554.2 ms |
| query rank time: code_xray / grep / size | 11.21 / 5.56 / 0.05 ms | 17.39 / 7.45 / 0.08 ms |
| full CLI `--json` wall-clock (fresh process) | 416.3 ms | 497.3 ms |

## Headline result (10 held-out commits per repo)

| repo | method | Hit@5 | Hit@10 | Recall@5 | Recall@10 |
|---|---|---|---|---|---|
| VANE-Q | code_xray | 0.900 | 1.000 | 0.452 | 0.796 |
| VANE-Q | grep | 1.000 | 1.000 | 0.759 | 0.932 |
| VANE-Q | size | 0.700 | 0.800 | 0.395 | 0.619 |
| VANE-Q | (diag) lexical_idf, no graph | 1.000 | 1.000 | 0.825 | 0.915 |
| KSGT | code_xray | 1.000 | 1.000 | 0.800 | 0.950 |
| KSGT | grep | 1.000 | 1.000 | 0.900 | 0.950 |
| KSGT | size | 0.400 | 0.600 | 0.200 | 0.300 |
| KSGT | (diag) lexical_idf, no graph | 1.000 | 1.000 | 1.000 | 1.000 |

Tail (derived from the same target ranks): at k=20 `code_xray` reaches Recall 0.975 (VANE-Q) and 1.000 (KSGT), against grep 0.986 / 1.000.

## Per-commit detail — VANE-Q

| # | commit | subject | targets | code_xray ranks | grep ranks | size ranks |
|---|---|---|---|---|---|---|
| 1 | `2f72e2c` | perf: measure the walk-forward loop in Python, NumPy and Rust | 2 | 2 / 10 | 1 / 3 | 11 / 38 |
| 2 | `21e9992` | study: decide the two legs at each close, execute at the next one | 2 | 4 / 11 | 1 / 2 | 1 / 18 |
| 3 | `05ad3f6` | feat: exempt the four unhedged Korea-listed S&P 500 funds from position limits | 3 | 4 / 1 / 9 | 1 / 2 / 3 | 3 / 9 / 5 |
| 4 | `c362cd0` | fix: stop dropping paper decisions that cannot be priced | 2 | 8 / 15 | 2 / 8 | 21 / 39 |
| 5 | `23f0df5` | Add reproducible friction stress for the Korean industry rules with tests | 2 | 1 / 5 | 1 / 2 | 6 / 15 |
| 6 | `c24e612` | Let Listed Index Funds Use The Whole Cash And Keep The Ten Percent Stock Limit | 4 | 6 / 4 / 1 / 9 | 4 / 1 / 2 / 3 | 2 / 3 / 9 / 5 |
| 7 | `bff9bd0` | Take Loss Switch Days And Weeks From The Date | 7 | 19 / 15 / 13 / 9 / 5 / 1 / 7 | 172 / 12 / 17 / 7 / 4 / 9 / 2 | 24 / 7 / 8 / 2 / 3 / 9 / 5 |
| 8 | `f051a18` | Require Ordered Dates And One Spelling Per Stock In The Paper Ledger | 6 | 8 / 6 / 9 / 10 / 1 / 11 | 3 / 6 / 10 / 9 / 2 / 1 | 7 / 2 / 12 / 3 / 9 / 5 |
| 9 | `8bf2797` | Drop The Ten Percent Drawdown Switch And Exempt Index Funds From Name Limits | 5 | 7 / 8 / 4 / 1 / 11 | 6 / 3 / 1 / 4 / 5 | 7 / 2 / 3 / 9 / 5 |
| 10 | `895e10e` | Count Overnight Falls In Loss Switches And Update 2026 Sell Costs | 4 | 26 / 2 / 7 / 4 | 17 / 11 / 3 / 1 | 27 / 16 / 2 / 3 |

## Per-commit detail — KSGT

| # | commit | subject | targets | code_xray ranks | grep ranks | size ranks |
|---|---|---|---|---|---|---|
| 1 | `530b72b` | Add the R9.34 dependency cone split with six new unit tests | 2 | 3 / 5 | 3 / 1 | 3 / 16 |
| 2 | `7fab2b0` | Add the R9.33 Wildness Peak Survival and Unit Tests | 2 | 1 / 5 | 3 / 1 | 5 / 34 |
| 3 | `1cdb536` | Add the R9.32 Resource Preservation, Unit Tests and Fixtures | 2 | 3 / 5 | 12 / 1 | 13 / 81 |
| 4 | `7160a9a` | Add the R9.31 Connective Long-Range Gap and Unit Tests | 2 | 3 / 4 | 2 / 1 | 17 / 57 |
| 5 | `493eb19` | Add the R9.30 Revision Dependency Cone and Unit Tests | 2 | 3 / 4 | 2 / 1 | 3 / 16 |
| 6 | `d590c30` | Add the R9.29 Peak Preservation Guard and Unit Tests | 2 | 3 / 4 | 2 / 1 | 6 / 35 |
| 7 | `8d2a00e` | Add the R9.28 Flattening Guard and Unit Tests | 2 | 3 / 6 | 6 / 1 | 4 / 19 |
| 8 | `aedfb88` | Add the R9.27 HF Corpus Admission Gate and Unit Tests | 2 | 3 / 8 | 5 / 1 | 43 / 31 |
| 9 | `b09ff8c` | Add the R9.26 Cited-Quote Precheck v2 Audit Script and Unit Tests | 2 | 5 / 6 | 2 / 1 | 8 / 32 |
| 10 | `af2f280` | Add the R9.26 Cited-Quote Precheck v2 Candidate Module and Unit Tests | 2 | 4 / 12 | 3 / 1 | 194 / 70 |

## Design-iteration log (disclosed)

The first run of the tool was measured before the final defaults were fixed, and two defects were found and corrected. This is disclosed because the held-out commits were visible to the author during iteration:

1. **v1.0 raw-count query seeds** (matched-term count + occurrence) ranked VANE-Q Hit@5 0.700 / KSGT 0.100. Generic words such as "unit"/"tests" seeded ~100 files and drowned the rare terms. Fix: IDF-weighted seeds (`idf = ln((N+1)/(df+1)) + 1`, `tf = 1 + ln(1 + count)`), the standard lexical weighting — not a parameter fitted to the targets.
2. **v1.0 name-only call resolution** ("if a callee name is a unique symbol in the repo, link to its file") created 116- and 62-in-edge false hubs in KSGT from incidental method names (`push`, `sha`, `main`, `run`). Fix: cross-file calls resolve only through explicit import/require/use bindings; ambiguous name-only guessing was deleted. After this fix (still raw-count seeds) Hit@5 was 0.900 / 0.800; after IDF seeds the final numbers above.

No threshold (alpha, edge weights, co-change Jaccard cut, bulk-commit limit) was tuned on the held-out commits; they are round, documented constants set from the start.

## Honest verdict

- **Where `code_xray` wins**: compression and cost — the default one-screen map is **380x / 444x smaller** than the codebase in bytes (571 / 625 estimated tokens vs 217k / 278k) and indexes in ~0.5 s. It beats the naive size baseline on every metric of both repos (Hit@5 0.900 vs 0.700; 1.000 vs 0.400). On KSGT it ties simple grep on Hit@5 and Hit@10. On the 7-file VANE-Q commit `bff9bd0` its worst target rank is 19 vs grep's 172 — graph spread does surface coupled files that keyword grep misses.
- **Where it ties**: Hit@10 = 1.000 on both repos (same as grep); KSGT Hit@5 = 1.000 (same as grep).
- **Where it loses**: Recall@5 and Recall@10 on both repos vs simple keyword grep (VANE-Q 0.452/0.796 vs 0.759/0.932; KSGT 0.800/0.950 vs 0.900/0.950); VANE-Q Hit@5 0.900 vs 1.000 (commit `c362cd0` ranks 8 / 15 under PageRank, 2 / 8 under grep). It is also slower per query than grep (11–17 ms vs 6–7 ms).
- **Why (diagnostic)**: the same IDF seeds **without** graph spread score Recall@5 0.825 / 1.000. PageRank propagation (alpha 0.85) dilutes the direct lexical evidence on these graphs. The graph adds candidate-generation breadth at top-20 recall (0.975 / 1.000), not top-5 precision.
- **Conclusion**: the structural map is worth its ~600 tokens as an orientation/compression tool (core files, fan-in/out, churn, token budget per file), and its query mode is a reasonable candidate generator — but for a commit-subject query, simple keyword grep (or plain IDF lexical ranking) remains the stronger top-5 localizer on these two repositories. No evidence here supports a prompt-prose rule; the tool is measured, and the measurement says where it does not win.

## Reproduce

```bash
git clone --depth 60 <repo> repo            # same depth as the receipt
python3 tools/code_xray/bench_empirical.py repo --n 10 --json-out receipt.json
```
