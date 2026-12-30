# code_xray

**Deterministic static code map, dependency/reference graph and git co-change ranker — stdlib only, read-only, offline, zero LLM tokens.**

`code_xray` turns a repository into a compact ranked map: one screen of `file:line` rows with `rank`, `fan_in`, `fan_out`, `churn` and `est_tokens` (`bytes / 4`), or the same data as compact JSON. Symbols are extracted with the Python `ast` module (fidelity `AST`) and with clearly labelled structural regular expressions for Rust and JS/TS/MJS/CJS (fidelity `structural-regex`). Every ranking is deterministic: no clock, no randomisation, no network, no model call.

It is a **tool**, not a gate: it makes no pass/fail verdict and no prompt-prose rule is involved. Part of [code-rigor](https://github.com/WhoSia/code-rigor).

## Quick start

```bash
python3 tools/code_xray/code_xray.py .                       # one-screen ranked map (top 20)
python3 tools/code_xray/code_xray.py . --top 50              # longer table
python3 tools/code_xray/code_xray.py . --json                # compact JSON (schema code_xray/v1)
python3 tools/code_xray/code_xray.py . --query "pin check"   # query seeded personalized PageRank
python3 tools/code_xray/code_xray.py . --no-git              # skip git churn/co-change features
python3 tools/code_xray/code_xray.py . --history-rev HEAD~10 # cut history at a revision (leak-free eval)
python3 tools/code_xray/code_xray.py . --symbols --json      # include every symbol of ranked files
```

Exit codes: `0` ok, `2` usage or IO error. Python 3.10+, no dependencies.

```text
code_xray v1.0.0  files=175  bytes=868,615  est_tokens=217,153  symbols=1465  history=6bc58cd477c6(7 commits)  edges: import=187 call=126 ref=89 cochange=10
  #  file:line                                           score fan_in fan_out churn  est_tok  fidelity
  1  research/gdpc1_nowcast.py:17                       0.1206     17       1     0      969  AST
  2  research/gdpc1_vintage.py:20                       0.1076      7       1     0     1256  AST
...
```

## What is extracted

| Language | Parser | Fidelity label | Symbols | Graph inputs |
|---|---|---|---|---|
| Python `.py` | `ast` | `AST` (or `AST-error` when the file does not parse) | `class`, `function`, `method` with line | imports (`import` / `from ... import`), calls (`f()`, `mod.f()`) resolved through import bindings |
| Rust `.rs` | structural regex | `structural-regex` | `struct`, `enum`, `trait`, `impl`, `function`, `method` with line | `use crate::...` / `mod x;`, path calls `A::b()` resolved through `use` bindings |
| JS/TS `.js .mjs .cjs .jsx .ts .tsx .mts .cts` | structural regex | `structural-regex` | `function` (declaration, arrow, function expression), `class`, `method` with line | `require()` / `import ... from`, calls `f()` and `obj.f()` resolved through require/import bindings |

Every JSON row carries its `fidelity` field, and the summary reports the split (`{"AST": 149, "structural-regex": 26}`), so a consumer always knows how a file was parsed.

## Graph model

Directed edge `A -> B` means "A depends on / refers to B". One combined weight per pair:

| Edge origin | Weight | Source |
|---|---|---|
| import / use / require | 1.0 | resolved module spec in file A that maps to tracked file B |
| resolved call | 0.5 | call to a name bound by A's imports (ambiguous name-only guessing is deliberately NOT used: it produced false hubs on real repos) |
| path reference | 0.5 | A's text mentions B's basename (basenames shorter than 6 chars and generic names like `index.js` / `mod.rs` are skipped) |
| temporal co-change | 2.0 x Jaccard | files changed together in the same non-merge commit |

`fan_in` = number of distinct files pointing at a file; `fan_out` = number of distinct files it points at.

### Git churn and temporal co-change

`git log --no-merges --no-renames --numstat` (up to `--git-max-commits`, default 300) gives, per file, `churn` = commits touching it and `churn_lines` = added + deleted lines. Co-change coupling between two files is `Jaccard = pair_commits / (commits_a + commits_b - pair_commits)`; a pair becomes an edge when `pair_commits >= 2` or `Jaccard >= 0.34`. Commits touching more than 30 code files (initial imports / bulk commits, including a shallow clone's graft boundary) are excluded from churn and co-change so they cannot manufacture a dense clique. `--history-rev REV` computes the history features only from commits reachable from `REV` (used to hold out evaluation commits).

### Ranking: deterministic personalized PageRank

Power iteration on the column-normalised graph with damping `alpha = 0.85`, convergence tolerance `1e-12`, at most 200 iterations; dangling mass returns to the personalization vector. Ties break by `churn` then path, so the ordering is byte-identical across runs.

- **No query** (`--query` omitted): uniform personalization = global structural PageRank. This is the "where is the core of this repo" map.
- **With query**: query terms are tokenized (lowercase; stopwords and tokens shorter than 3 chars dropped; `snake_case` also split into parts). Each file gets an IDF-weighted lexical seed `sum_t idf(t) * (1 + ln(1 + tf_t))` with `idf(t) = ln((N + 1) / (df(t) + 1)) + 1`. That seed vector is the personalization vector of the PageRank. If no term matches any file, the ranking falls back to the global PageRank.

### JSON shape (`schema: "code_xray/v1"`)

`root`, `query`, `terms`, `summary` (`files`, `bytes`, `lines`, `est_tokens`, `symbols`, `languages`, `fidelity`, `history_rev`, `history_commits`, `graph`, `index_ms`) and `ranked[]` with `rank`, `file`, `line`, `score`, `fan_in`, `fan_out`, `churn`, `churn_lines`, `bytes`, `loc`, `est_tokens`, `fidelity`, `symbols`, `top_symbol`. `est_tokens = bytes // 4`.

## Empirical benchmark (honest, leak-free)

`bench_empirical.py` runs a leak-free recall test on real repositories: the last 10 non-merge commits that change >= 2 code files are held out; churn and co-change are cut at the parent of the oldest held-out commit (asserted with `git merge-base --is-ancestor`); the commit subject is the query and the changed code files are the targets. Three methods share the same file universe: `code_xray`, size/LOC ranking, and simple keyword grep.

```bash
python3 tools/code_xray/bench_empirical.py <repo> [<repo2> ...] --n 10 --json-out receipt.json
```

Result on 2026-12-30 (two WhoSia repos, 20 held-out commits; details in [`BENCHMARK_RECEIPT_2026-12-30.md`](BENCHMARK_RECEIPT_2026-12-30.md)):

| repo | method | Hit@5 | Hit@10 | Recall@5 | Recall@10 |
|---|---|---|---|---|---|
| VANE-Q (175 files, 868 KB) | code_xray | 0.900 | 1.000 | 0.452 | 0.796 |
| | grep | 1.000 | 1.000 | 0.759 | 0.932 |
| | size | 0.700 | 0.800 | 0.395 | 0.619 |
| KSGT (276 files, 1.11 MB) | code_xray | 1.000 | 1.000 | 0.800 | 0.950 |
| | grep | 1.000 | 1.000 | 0.900 | 0.950 |
| | size | 0.400 | 0.600 | 0.200 | 0.300 |

Honest verdict: the one-screen map compresses the codebase ~380x (VANE-Q) / ~444x (KSGT) in bytes (2.3 KB / 2.5 KB vs 868 KB / 1.11 MB), and `code_xray` ties simple grep on Hit@10 (1.000) and beats the naive size baseline everywhere. It does **not** beat simple grep on Recall@5/10 on either repo, and it loses to its own IDF lexical seeds without graph spread — PageRank propagation over these graphs dilutes the lexical signal. Use the map for orientation and candidate generation (top-20 recall 0.975 / 1.000); use grep/lexical ranking when you want the smallest top-5. Full numbers, per-commit ranks and the design-iteration log are in the receipt.

## Tests

```bash
python3 -m unittest tests.test_code_xray -v     # 17 cases: parsers, resolution, PageRank, git holdout, CLI, bench
```
