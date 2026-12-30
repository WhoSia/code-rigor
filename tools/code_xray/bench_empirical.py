#!/usr/bin/env python3
"""Leak-free empirical benchmark for code_xray against two naive baselines.

For a repository, the last N non-merge commits that change at least two code files
are held out.  History features (churn and temporal co-change coupling) are computed
only up to the parent of the oldest held-out commit, so no held-out commit can reach
any feature.  For each held-out commit the commit subject is the query and the code
files it changed are the targets.

Methods compared (same file universe = code files in the HEAD snapshot):
  1. code_xray  - query keywords seed a personalized PageRank over dependency/call/
                  reference/co-change edges (the tool itself)
  2. size       - naive baseline A: files ranked by byte size descending
  3. grep       - naive baseline B: files ranked by substring keyword match count
                  from the commit subject (same query terms as code_xray)

Metrics: Hit@5 / Hit@10 (any target in the top k) and Recall@5 / Recall@10 (share
of targets in the top k), averaged over the held-out commits, plus wall-clock ms.

Usage:
  python3 bench_empirical.py <repo> [<repo2> ...] [--n 10] [--json-out FILE]
"""
# code-rigor: ignore-file G1_NESTED_SCAN — benchmark aggregation loops over (commits x files); bounded input.
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import code_xray  # noqa: E402


def git(repo: Path, args: list[str]) -> str:
    """Run a read-only git command in ``repo`` and return stdout."""
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def list_commits(repo: Path, limit: int = 400) -> list[dict[str, Any]]:
    """Return non-merge commits newest-first with hash, date, subject and changed files."""
    out = git(repo, ["log", "--no-merges", "--no-renames", "--name-only", f"--max-count={limit}",
                     "--format=@@@%H|%cs|%s"])
    commits: list[dict[str, Any]] = []
    for chunk in out.split("@@@")[1:]:
        lines = chunk.splitlines()
        if not lines:
            continue
        sha, date, subject = (lines[0].split("|", 2) + ["", ""])[:3]
        files = [ln.strip() for ln in lines[1:] if ln.strip()]
        commits.append({"sha": sha, "date": date, "subject": subject, "files": files})
    return commits


def select_holdout(commits: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    """Pick the last ``n`` commits that change at least two code files."""
    picked: list[dict[str, Any]] = []
    for c in commits:
        code = [f for f in c["files"] if Path(f).suffix.lower() in code_xray.CODE_EXTENSIONS]
        if len(code) >= 2:
            picked.append({**c, "code_files": code})
        if len(picked) >= n:
            break
    return picked


def rank_positions(ordered: list[str]) -> dict[str, int]:
    """Map file path -> 1-based rank."""
    return {p: i + 1 for i, p in enumerate(ordered)}


def hits(targets: list[str], pos: dict[str, int], k: int) -> tuple[int, float]:
    """Return (any-hit-in-top-k, recall@k) for one commit."""
    top = {p for p, r in pos.items() if r <= k}
    found = sum(1 for t in targets if t in top)
    return (1 if found else 0), (found / len(targets) if targets else 0.0)


def evaluate_repo(repo: str | Path, n: int = 10) -> dict[str, Any]:
    """Run the full leak-free comparison on one repository."""
    repo_path = Path(repo).resolve()
    head = git(repo_path, ["rev-parse", "HEAD"]).strip()
    commits = list_commits(repo_path)
    holdout = select_holdout(commits, n)
    if not holdout:
        raise RuntimeError(f"no multi-file code commits found in {repo_path}")
    oldest = holdout[-1]["sha"]
    boundary = git(repo_path, ["rev-parse", f"{oldest}^"]).strip()
    leak = [c["sha"] for c in holdout if subprocess.run(
        ["git", "-C", str(repo_path), "merge-base", "--is-ancestor", c["sha"], boundary]).returncode == 0]
    if leak:
        raise RuntimeError(f"leak guard: held-out commits are ancestors of boundary: {leak}")

    t0 = time.perf_counter()
    idx = code_xray.RepoIndex.build(repo_path, history_rev=boundary)
    index_ms = (time.perf_counter() - t0) * 1000.0
    paths = [f.path for f in idx.files]
    summary = idx.summary()

    # Baseline A: size ranking (bytes desc, path asc) - computed once.
    t_size = time.perf_counter()
    size_order = [f.path for f in sorted(idx.files, key=lambda f: (-f.size_bytes, f.path))]
    size_ms = (time.perf_counter() - t_size) * 1000.0
    size_pos = rank_positions(size_order)

    rows: list[dict[str, Any]] = []
    for c in holdout:
        targets = [f for f in c["code_files"] if f in set(paths)]
        query = c["subject"]
        terms = code_xray.query_terms(query)

        t = time.perf_counter()
        xray_ranked = idx.rank(query)
        xray_ms = (time.perf_counter() - t) * 1000.0
        xray_pos = rank_positions([r.path for r in xray_ranked])

        t = time.perf_counter()
        scores = code_xray.keyword_scores(idx.files, terms)
        order = sorted(range(len(idx.files)),
                       key=lambda i: (-scores[i][0], -scores[i][1], idx.files[i].path))
        grep_ms = (time.perf_counter() - t) * 1000.0
        grep_pos = rank_positions([idx.files[i].path for i in order])

        # Diagnostic (not one of the 3 headline methods): the same IDF seeds without graph spread.
        seeds = idx.seed_scores(query)
        lex_order = sorted(range(len(idx.files)), key=lambda i: (-round(seeds[i], 9), idx.files[i].path))
        lexical_pos = rank_positions([idx.files[i].path for i in lex_order])

        row: dict[str, Any] = {
            "sha": c["sha"], "date": c["date"], "subject": query, "terms": terms,
            "targets": targets, "n_changed_total": len(c["files"]),
            "n_targets": len(targets),
        }
        for name, pos in (("code_xray", xray_pos), ("size", size_pos), ("grep", grep_pos),
                          ("lexical_idf", lexical_pos)):
            h5, r5 = hits(targets, pos, 5)
            h10, r10 = hits(targets, pos, 10)
            row[name] = {
                "hit5": h5, "hit10": h10, "recall5": round(r5, 4), "recall10": round(r10, 4),
                "target_ranks": [pos.get(t) for t in targets],
            }
        row["ms"] = {"code_xray": round(xray_ms, 2), "size": round(size_ms, 3), "grep": round(grep_ms, 2)}
        rows.append(row)

    def mean(metric: str, sub: str) -> float:
        return round(sum(r[metric][sub] for r in rows) / len(rows), 4)

    aggregate = {
        m: {sub: mean(m, sub) for sub in ("hit5", "hit10", "recall5", "recall10")}
        for m in ("code_xray", "size", "grep", "lexical_idf")
    }
    avg_ms = {
        "code_xray": round(sum(r["ms"]["code_xray"] for r in rows) / len(rows), 2),
        "grep": round(sum(r["ms"]["grep"] for r in rows) / len(rows), 2),
        "size": round(size_ms, 3),
        "index_ms": round(index_ms, 1),
    }

    # Output size / compression (default one-screen table, top 20; and compact JSON top 20).
    table = idx.format_table(None, top=code_xray.DEFAULT_TOP)
    table_bytes = len(table.encode("utf-8"))
    json_doc = json.dumps(idx.to_dict(None, top=code_xray.DEFAULT_TOP), ensure_ascii=False, separators=(",", ":"))
    json_bytes = len(json_doc.encode("utf-8"))
    compression = {
        "codebase": {"files": summary["files"], "lines": summary["lines"], "bytes": summary["bytes"],
                     "est_tokens": summary["est_tokens"], "symbols": summary["symbols"]},
        "table_top20_bytes": table_bytes, "table_top20_est_tokens": table_bytes // 4,
        "json_top20_bytes": json_bytes, "json_top20_est_tokens": json_bytes // 4,
        "table_compression_bytes": round(summary["bytes"] / table_bytes, 1) if table_bytes else 0.0,
        "table_compression_tokens": round(summary["est_tokens"] / max(1, table_bytes // 4), 1),
        "json_compression_bytes": round(summary["bytes"] / json_bytes, 1) if json_bytes else 0.0,
    }

    # Full CLI wall-clock (indexing + graph + history + table) in a fresh process.
    t = time.perf_counter()
    proc = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "code_xray.py"), str(repo_path),
                           "--history-rev", boundary, "--json"], capture_output=True, text=True, check=False)
    cli_ms = (time.perf_counter() - t) * 1000.0
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[:500])
    return {
        "repo": repo_path.name, "head": head, "boundary": boundary, "n_holdout": len(rows),
        "summary": summary, "aggregate": aggregate, "avg_ms": avg_ms,
        "compression": compression, "cli_ms_json": round(cli_ms, 1), "cli_json_bytes": len(proc.stdout.encode("utf-8")),
        "leak_guard": "PASS (0 held-out commits reachable from history boundary)",
        "rows": rows,
    }


def print_report(result: dict[str, Any]) -> None:
    """Print a compact markdown report for one repository."""
    print(f"\n## {result['repo']}  (HEAD {result['head'][:12]}, history boundary {result['boundary'][:12]})")
    s = result["summary"]
    c = result["compression"]
    print(f"indexed: {s['files']} code files, {s['lines']:,} lines, {s['bytes']:,} bytes, "
          f"~{s['est_tokens']:,} est tokens, {s['symbols']} symbols, {s['languages']}, "
          f"fidelity {s['fidelity']}, history {s['history_commits']} commits")
    print(f"graph: {s['graph']}")
    print(f"output: table top-20 {c['table_top20_bytes']:,} B (~{c['table_top20_est_tokens']:,} tok) "
          f"= {c['table_compression_bytes']}x bytes / {c['table_compression_tokens']}x tokens; "
          f"JSON top-20 {c['json_top20_bytes']:,} B = {c['json_compression_bytes']}x bytes")
    print(f"runtime: index {result['avg_ms']['index_ms']} ms; query rank xray {result['avg_ms']['code_xray']} ms "
          f"vs grep {result['avg_ms']['grep']} ms; CLI --json {result['cli_ms_json']} ms")
    print(f"leak guard: {result['leak_guard']}")
    print("\n| # | commit | subject | targets | xray ranks | grep ranks | size ranks |")
    print("|---|---|---|---|---|---|---|")
    for i, r in enumerate(result["rows"], 1):
        def fmt(m: str) -> str:
            return "/".join("—" if x is None else str(x) for x in r[m]["target_ranks"])
        print(f"| {i} | `{r['sha'][:7]}` | {r['subject'][:70]} | {len(r['targets'])} | {fmt('code_xray')} | "
              f"{fmt('grep')} | {fmt('size')} |")
    print("\n| method | Hit@5 | Hit@10 | Recall@5 | Recall@10 |")
    print("|---|---|---|---|---|")
    for m in ("code_xray", "grep", "size"):
        a = result["aggregate"][m]
        print(f"| {m} | {a['hit5']:.3f} | {a['hit10']:.3f} | {a['recall5']:.3f} | {a['recall10']:.3f} |")
    a = result["aggregate"]["lexical_idf"]
    print(f"| (diag) lexical_idf no-graph | {a['hit5']:.3f} | {a['hit10']:.3f} | {a['recall5']:.3f} | {a['recall10']:.3f} |")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("repos", nargs="+")
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--json-out", default="")
    args = p.parse_args(argv)
    results = [evaluate_repo(r, args.n) for r in args.repos]
    for res in results:
        print_report(res)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nJSON receipt written to {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
