#!/usr/bin/env python3
"""Unit tests for tools/code_xray/code_xray.py (stdlib unittest, no network)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "code_xray" / "code_xray.py"
BENCH = ROOT / "tools" / "code_xray" / "bench_empirical.py"
sys.path.insert(0, str(ROOT / "tools" / "code_xray"))
import code_xray as cx  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ParsePython(unittest.TestCase):
    def test_symbols_imports_calls(self):
        src = (
            "import os\n"
            "from pkg.util import helper\n"
            "\n"
            "class Store:\n"
            "    def get(self, key):\n"
            "        return helper(key)\n"
            "\n"
            "def compute(x):\n"
            "    return Store().get(x)\n"
        )
        parsed = cx.parse_source("pkg/store.py", "python", src)
        self.assertEqual(parsed.fidelity, "AST")
        self.assertIn(cx.Symbol("Store", "class", 4), parsed.symbols)
        self.assertIn(cx.Symbol("get", "method", 5), parsed.symbols)
        self.assertIn(cx.Symbol("compute", "function", 8), parsed.symbols)
        self.assertIn("os", parsed.imports)
        self.assertIn("pkg.util", parsed.imports)
        self.assertEqual(parsed.local_imports.get("helper"), "pkg.util")
        self.assertIn("helper", parsed.calls)
        self.assertIn("get", parsed.calls)
        self.assertEqual(parsed.loc, 9)

    def test_syntax_error_is_marked(self):
        parsed = cx.parse_source("bad.py", "python", "def broken(:\n    pass\n")
        self.assertEqual(parsed.fidelity, "AST-error")
        self.assertEqual(parsed.symbols, [])


class ParseRust(unittest.TestCase):
    def test_structural_symbols_and_uses(self):
        src = (
            "use crate::costs::CostModel;\n"
            "pub struct Ledger {\n"
            "    size: usize,\n"
            "}\n"
            "pub enum Side { Buy, Sell }\n"
            "impl Ledger {\n"
            "    pub fn new() -> Self {\n"
            "        Ledger::build()\n"
            "    }\n"
            "}\n"
            "pub fn helper(x: f64) -> f64 { x * 2.0 }\n"
            "mod extra;\n"
        )
        parsed = cx.parse_source("src/ledger.rs", "rust", src)
        self.assertEqual(parsed.fidelity, "structural-regex")
        kinds = {(s.name, s.kind) for s in parsed.symbols}
        self.assertIn(("Ledger", "struct"), kinds)
        self.assertIn(("Side", "enum"), kinds)
        self.assertIn(("new", "method"), kinds)
        self.assertIn(("helper", "function"), kinds)
        self.assertIn("costs", parsed.imports)
        self.assertIn("extra", parsed.imports)
        self.assertEqual(parsed.local_imports.get("CostModel"), "costs")
        self.assertIn("build", parsed.calls)


class ParseJs(unittest.TestCase):
    def test_structural_symbols_and_imports(self):
        src = (
            "import fs from 'node:fs';\n"
            "const {readFile}=require('./util.cjs');\n"
            "const G=require('./gate.cjs');\n"
            "export function run(x){ return G.check(x); }\n"
            "class Box {}\n"
            "const arrow = (x) => x + 1;\n"
        )
        parsed = cx.parse_source("tool/main.cjs", "js", src)
        self.assertEqual(parsed.fidelity, "structural-regex")
        kinds = {(s.name, s.kind) for s in parsed.symbols}
        self.assertIn(("run", "function"), kinds)
        self.assertIn(("Box", "class"), kinds)
        self.assertIn(("arrow", "function"), kinds)
        self.assertEqual(parsed.local_imports.get("G"), "./gate.cjs")
        self.assertEqual(parsed.local_imports.get("readFile"), "./util.cjs")
        self.assertEqual(parsed.local_imports.get("fs"), "node:fs")
        self.assertIn("check", parsed.calls)
        self.assertIn("G.check", parsed.calls)


class GraphResolution(unittest.TestCase):
    def test_python_import_and_call_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "pkg/a.py", "from pkg.b import helper\n\ndef run():\n    return helper()\n")
            _write(root, "pkg/b.py", "def helper():\n    return 1\n")
            _write(root, "pkg/c.py", "def unrelated():\n    return 2\n")
            _write(root, "pkg/__init__.py", "")
            idx = cx.RepoIndex.build(root, use_git=False)
            self.assertGreaterEqual(idx.weights["pkg/a.py"].get("pkg/b.py", 0.0), cx.EDGE_IMPORT)
            self.assertEqual(idx.fan_in["pkg/b.py"], 1)
            self.assertGreaterEqual(idx.fan_out["pkg/a.py"], 1)
            self.assertEqual(idx.fan_in["pkg/c.py"], 0)
            top = idx.rank("unrelated", top=1)[0]
            self.assertEqual(top.path, "pkg/c.py")

    def test_js_require_edge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "lib/gate.cjs", "function check(x){ return x; }\nmodule.exports={check};\n")
            _write(root, "lib/main.cjs", "const G=require('./gate.cjs');\nfunction run(x){ return G.check(x); }\n")
            idx = cx.RepoIndex.build(root, use_git=False)
            self.assertGreaterEqual(idx.weights["lib/main.cjs"].get("lib/gate.cjs", 0.0), cx.EDGE_IMPORT)
            self.assertGreaterEqual(idx.fan_in["lib/gate.cjs"], 1)

    def test_rust_use_edge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/costs.rs", "pub struct CostModel;\nimpl CostModel {\n    pub fn new() -> Self { CostModel }\n}\n")
            _write(root, "src/main.rs", "use crate::costs::CostModel;\nfn go() { let _ = CostModel::new(); }\n")
            idx = cx.RepoIndex.build(root, use_git=False)
            self.assertGreaterEqual(idx.weights["src/main.rs"].get("src/costs.rs", 0.0), cx.EDGE_IMPORT)
            self.assertGreaterEqual(idx.fan_in["src/costs.rs"], 1)


class PageRank(unittest.TestCase):
    def test_chain_ranks_seed_highest_and_sums_to_one(self):
        weights = {"a": {"b": 1.0}, "b": {"c": 1.0}, "c": {}}
        ranks = cx.pagerank(weights, [1.0, 0.0, 0.0])
        self.assertAlmostEqual(sum(ranks), 1.0, places=9)
        self.assertGreater(ranks[0], ranks[1])
        self.assertGreater(ranks[1], ranks[2])

    def test_deterministic_repeat(self):
        weights = {"a": {"b": 1.0, "c": 0.5}, "b": {"c": 1.0}, "c": {"a": 0.25}, "d": {}}
        r1 = cx.pagerank(weights, [0.0, 1.0, 1.0, 0.0])
        r2 = cx.pagerank(weights, [0.0, 1.0, 1.0, 0.0])
        self.assertEqual(r1, r2)

    def test_uniform_without_query(self):
        weights = {"a": {}, "b": {}}
        self.assertEqual(cx.pagerank(weights), [0.5, 0.5])

    def test_query_terms_drop_stopwords_and_short_tokens(self):
        terms = cx.query_terms("Add the R9.33 Wildness Peak Survival and Unit Tests")
        self.assertEqual(terms, ["wildness", "peak", "survival", "unit", "tests"])
        self.assertEqual(cx.query_terms("pin_check and ticket_lint"), ["pin_check", "pin", "check", "ticket_lint", "ticket", "lint"])

    def test_idf_seeds_favour_rare_terms(self):
        lowers = ["unit tests peak", "unit tests other", "unit tests more", "wildness peak"]
        seeds = cx.idf_weighted_seeds(lowers, ["wildness", "peak", "unit"])
        self.assertEqual(max(range(len(seeds)), key=lambda i: seeds[i]), 3)


@unittest.skipUnless(shutil.which("git"), "git is required for history tests")
class GitHistoryAndHoldout(unittest.TestCase):
    def _make_repo(self, root: Path) -> tuple[str, str, str]:
        _git(root.parent, "init", "-q", str(root))
        _git(root, "config", "user.name", "Test")
        _git(root, "config", "user.email", "test@example.com")
        _write(root, "a.py", "def a():\n    return 1\n")
        _write(root, "b.py", "def b():\n    return 2\n")
        _write(root, "c.py", "def c():\n    return 3\n")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "Add a b c")
        c1 = _git(root, "rev-parse", "HEAD")
        _write(root, "a.py", "def a():\n    return 10\n")
        _write(root, "b.py", "def b():\n    return 20\n")
        _git(root, "commit", "-q", "-am", "Change a and b")
        c2 = _git(root, "rev-parse", "HEAD")
        _write(root, "a.py", "def a():\n    return 100\n")
        _write(root, "d.py", "def d():\n    return 4\n")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "Change a and add d")
        c3 = _git(root, "rev-parse", "HEAD")
        return c1, c2, c3

    def test_cochange_and_history_rev_exclude_held_out_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            _, c2, c3 = self._make_repo(root)
            idx = cx.RepoIndex.build(root, history_rev=c2)
            self.assertEqual(idx.history.churn.get("a.py"), 2)
            self.assertEqual(idx.history.churn.get("b.py"), 2)
            self.assertEqual(idx.history.churn.get("d.py", 0), 0)
            self.assertGreater(idx.weights["a.py"].get("b.py", 0.0), 0.0)
            self.assertEqual(idx.weights["a.py"].get("d.py", 0.0), 0.0)
            self.assertEqual(idx.history.commits, 2)
            self.assertTrue(_git(root, "rev-parse", "--short=12", c2) == idx.history.rev)
            held_out_is_ancestor = subprocess.run(
                ["git", "-C", str(root), "merge-base", "--is-ancestor", c3, c2]).returncode == 0
            self.assertFalse(held_out_is_ancestor)

    def test_repo_index_deterministic_and_ranked_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            self._make_repo(root)
            idx1 = cx.RepoIndex.build(root)
            idx2 = cx.RepoIndex.build(root)
            doc1 = idx1.to_dict("Change a and b", top=5)
            doc2 = idx2.to_dict("Change a and b", top=5)
            self.assertEqual(doc1["ranked"], doc2["ranked"])
            self.assertEqual(doc1["schema"], "code_xray/v1")
            for row in doc1["ranked"]:
                self.assertEqual(row["est_tokens"], row["bytes"] // 4)
                for key in ("rank", "file", "line", "score", "fan_in", "fan_out", "churn", "fidelity"):
                    self.assertIn(key, row)


class Cli(unittest.TestCase):
    def test_json_and_table_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "x.py", "def alpha():\n    return 1\n")
            _write(root, "y.py", "from x import alpha\n\ndef beta():\n    return alpha()\n")
            proc = subprocess.run([sys.executable, str(TOOL), str(root), "--no-git", "--json", "--top", "3"],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            doc = json.loads(proc.stdout)
            self.assertEqual(doc["schema"], "code_xray/v1")
            self.assertEqual(len(doc["ranked"]), 2)
            self.assertEqual(doc["summary"]["files"], 2)
            proc2 = subprocess.run([sys.executable, str(TOOL), str(root), "--no-git", "--top", "1"],
                                   capture_output=True, text=True, check=False)
            self.assertEqual(proc2.returncode, 0)
            lines = proc2.stdout.splitlines()
            self.assertTrue(any("file:line" in ln for ln in lines))
            self.assertTrue(any(":1" in ln for ln in lines))

    def test_missing_root_exits_2(self):
        proc = subprocess.run([sys.executable, str(TOOL), "/nonexistent/path/for/code_xray"], capture_output=True,
                              text=True, check=False)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("code_xray:", proc.stderr)


class BenchScript(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "git is required for benchmark tests")
    def test_benchmark_runs_leak_free_on_tiny_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            _git(tmp, "init", "-q", str(root))
            _git(root, "config", "user.name", "Test")
            _git(root, "config", "user.email", "test@example.com")
            _write(root, "alpha.py", "def alpha():\n    return 1\n")
            _write(root, "beta.py", "def beta():\n    return 2\n")
            _git(root, "add", "-A")
            _git(root, "commit", "-q", "-m", "Add alpha and beta")
            _write(root, "alpha.py", "def alpha():\n    return 1\n\ndef alpha_two():\n    return 2\n")
            _write(root, "beta.py", "def beta():\n    return 3\n")
            _git(root, "commit", "-q", "-am", "Change alpha and beta")
            out = Path(tmp) / "receipt.json"
            proc = subprocess.run([sys.executable, str(BENCH), str(root), "--n", "1", "--json-out", str(out)],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            result = json.loads(out.read_text(encoding="utf-8"))[0]
            self.assertEqual(result["n_holdout"], 1)
            self.assertIn("PASS", result["leak_guard"])
            self.assertEqual(result["rows"][0]["targets"], ["alpha.py", "beta.py"])
            for method in ("code_xray", "grep", "size"):
                self.assertIn("hit5", result["aggregate"][method])


if __name__ == "__main__":
    unittest.main()
