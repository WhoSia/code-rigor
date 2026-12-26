#!/usr/bin/env python3
"""Unit tests for gates/code_rigor.py (stdlib unittest, no network, no writes outside tmp)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "gates" / "code_rigor.py"
sys.path.insert(0, str(ROOT / "gates"))
import code_rigor  # noqa: E402


def gates_for(src: str, ext: str = ".py", cfg: dict | None = None) -> list[code_rigor.Finding]:
    cfg = dict(code_rigor.DEFAULT_CONFIG, **(cfg or {}))
    if ext == ".py":
        return code_rigor._python_gates(src, "sample.py", cfg)
    if ext == ".sql":
        return code_rigor._sql_file_gates(src, "sample.sql", cfg)
    return code_rigor._brace_language_gates(src, "sample" + ext, cfg)


def has(findings: list[code_rigor.Finding], gate: str, severity: str | None = None) -> bool:
    return any(f.gate == gate and (severity is None or f.severity == severity) for f in findings)


class GateG1NestedScan(unittest.TestCase):
    def test_nested_for_loops_error(self):
        src = "def f(xs, ys):\n    for x in xs:\n        for y in ys:\n            print(x, y)\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G1_NESTED_SCAN", "error"))

    def test_single_loop_clean(self):
        src = "def f(xs):\n    total = 0\n    for x in xs:\n        total += x\n    return total\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN"))

    def test_membership_test_in_loop_warning(self):
        src = "def f(xs, allowed):\n    out = []\n    for x in xs:\n        if x in allowed:\n            out.append(x)\n    return out\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G1_NESTED_SCAN", "warning"))

    def test_range_membership_not_flagged(self):
        src = "def f(xs, n):\n    out = []\n    for x in xs:\n        if x in range(n):\n            out.append(x)\n    return out\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN"))

    def test_string_concat_in_loop_warning(self):
        src = "def f(xs):\n    s = ''\n    for x in xs:\n        s += x\n    return s\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G1_NESTED_SCAN", "warning"))

    def test_membership_in_known_set_is_clean(self):
        src = ('def f(xs):\n'
               '    """Dedupe preserving order. Pre: iterable. Post: unique list."""\n'
               '    seen: set = set()\n'
               '    out = []\n'
               '    for x in xs:\n'
               '        if x in seen:\n'
               '            continue\n'
               '        seen.add(x)\n'
               '        out.append(x)\n'
               '    return out\n')
        fs = gates_for(src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN"))

    def test_membership_in_annotated_set_param_is_clean(self):
        src = ('def f(xs, allowed: set[str]):\n'
               '    """Filter. Pre: allowed is a set."""\n'
               '    out = []\n'
               '    for x in xs:\n'
               '        if x in allowed:\n'
               '            out.append(x)\n'
               '    return out\n')
        fs = gates_for(src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN"))

    def test_while_nested_in_for_error(self):
        src = "def f(n):\n    i = 0\n    for i in range(n):\n        while i < n:\n            i += 1\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G1_NESTED_SCAN", "error"))


class GateG2ErrorSwallow(unittest.TestCase):
    def test_except_pass_error(self):
        src = "def f():\n    try:\n        g()\n    except Exception:\n        pass\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G2_ERROR_SWALLOW", "error"))

    def test_except_continue_error(self):
        src = "def f(xs):\n    for x in xs:\n        try:\n            g(x)\n        except ValueError:\n            continue\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G2_ERROR_SWALLOW", "error"))

    def test_bare_except_warning(self):
        src = "def f():\n    try:\n        g()\n    except:\n        raise\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G2_ERROR_SWALLOW", "warning"))

    def test_log_and_reraise_clean(self):
        src = ("def f():\n    try:\n        g()\n    except ValueError as exc:\n"
               "        log.error('bad: %s', exc)\n        raise\n")
        fs = gates_for(src)
        self.assertFalse(has(fs, "G2_ERROR_SWALLOW"))


class GateG3RegexNested(unittest.TestCase):
    def test_nested_quantifier_error(self):
        src = "import re\nPAT = re.compile(r'(a+)+$')\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G3_REGEX_NESTED", "error"))

    def test_nested_star_error(self):
        src = "import re\n\ndef f(s):\n    return re.match(r'(.*)*x', s)\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G3_REGEX_NESTED", "error"))

    def test_safe_regex_clean(self):
        src = "import re\nPAT = re.compile(r'^[a-z0-9-]+$')\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G3_REGEX_NESTED"))

    def test_balanced_regex_clean(self):
        src = "import re\nPAT = re.compile(r'^\\d{4}-\\d{2}-\\d{2}$')\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G3_REGEX_NESTED"))


class GateG4SqlUnsafe(unittest.TestCase):
    def test_fstring_sql_error(self):
        src = "def f(cur, uid):\n    cur.execute(f'SELECT * FROM t WHERE id = {uid}')\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "error"))

    def test_format_sql_error(self):
        src = "def f(cur, uid):\n    cur.execute('DELETE FROM t WHERE id = {}'.format(uid))\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "error"))

    def test_parameterized_sql_clean(self):
        src = "def f(cur, uid):\n    cur.execute('SELECT id, name FROM t WHERE id = ?', (uid,))\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G4_SQL_UNSAFE"))

    def test_delete_without_where_error(self):
        src = "Q = 'DELETE FROM users'\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "error"))

    def test_delete_with_where_clean(self):
        src = "Q = 'DELETE FROM users WHERE id = ?'\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G4_SQL_UNSAFE"))

    def test_select_star_warning(self):
        src = "Q = 'SELECT * FROM users WHERE id = ?'\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "warning"))

    def test_sql_file_delete_without_where(self):
        fs = gates_for("DELETE FROM users;\nSELECT * FROM users;\n", ext=".sql")
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "error"))
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "warning"))

    def test_sql_file_create_table_without_pk_warning(self):
        fs = gates_for("CREATE TABLE t (a INT, b TEXT);\n", ext=".sql")
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "warning"))

    def test_sql_file_clean(self):
        fs = gates_for("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT);\nSELECT id FROM t WHERE id = 1;\n", ext=".sql")
        self.assertEqual(fs, [])


class GateG5SecretOrUnsafe(unittest.TestCase):
    def test_hardcoded_secret_error(self):
        src = "API_KEY = 'sk-live-1234567890abcdef'\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G5_SECRET_OR_UNSAFE", "error"))

    def test_placeholder_value_not_flagged(self):
        src = "API_KEY = 'example'\npassword = 'changeme'\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G5_SECRET_OR_UNSAFE", "error"))

    def test_env_lookup_clean(self):
        src = "import os\nAPI_KEY = os.environ['API_KEY']\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G5_SECRET_OR_UNSAFE"))

    def test_verify_false_error(self):
        src = "def f(session, url):\n    return session.get(url, verify=False)\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G5_SECRET_OR_UNSAFE", "error"))

    def test_absolute_home_path_warning(self):
        src = "P = '/home/user/data.csv'\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G5_SECRET_OR_UNSAFE", "warning"))

    def test_eval_dynamic_error(self):
        src = "def f(expr):\n    return eval(expr)\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G5_SECRET_OR_UNSAFE", "error"))

    def test_literal_eval_clean(self):
        src = "def f():\n    return eval('1 + 1')\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G5_SECRET_OR_UNSAFE", "error"))

    def test_world_writable_chmod_warning(self):
        src = "import os\ndef f(p):\n    os.chmod(p, 0o777)\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G5_SECRET_OR_UNSAFE", "warning"))


class GateG6Contract(unittest.TestCase):
    def test_public_function_without_contract_warning(self):
        src = ("def total(xs):\n"
               "    s = 0\n"
               "    for x in xs:\n"
               "        s += x\n"
               "    return s\n")
        fs = gates_for(src)
        self.assertTrue(has(fs, "G6_CONTRACT_MISSING", "warning"))

    def test_docstring_contract_clean(self):
        src = ('def total(xs):\n'
               '    """Return the sum of xs.\n\n'
               '    Pre: xs is a list of ints. Post: returns sum(xs).\n'
               '    """\n'
               '    s = 0\n'
               '    for x in xs:\n'
               '        s += x\n'
               '    return s\n')
        fs = gates_for(src)
        self.assertFalse(has(fs, "G6_CONTRACT_MISSING"))

    def test_type_hints_clean(self):
        src = ("def total(xs: list[int]) -> int:\n"
               "    s = 0\n"
               "    for x in xs:\n"
               "        s += x\n"
               "    return s\n")
        fs = gates_for(src)
        self.assertFalse(has(fs, "G6_CONTRACT_MISSING"))

    def test_private_helper_not_flagged(self):
        src = "def _helper(xs):\n    return len(xs)\n"
        fs = gates_for(src)
        self.assertFalse(has(fs, "G6_CONTRACT_MISSING"))


class GateG7ComplexityBudget(unittest.TestCase):
    def test_god_function_warning(self):
        body = "".join(f"    x{i} = {i}\n" for i in range(60))
        src = "def big():\n    \"\"\"Doc.\"\"\"\n" + body + "    return x1\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G7_COMPLEXITY_BUDGET", "warning"))

    def test_deep_nesting_warning(self):
        src = ("def f(a, b, c, d, e):\n"
               "    \"\"\"Doc.\"\"\"\n"
               "    if a:\n        if b:\n            if c:\n                if d:\n                    if e:\n                        return 1\n"
               "    return 0\n")
        fs = gates_for(src)
        self.assertTrue(has(fs, "G7_COMPLEXITY_BUDGET", "warning"))

    def test_many_params_warning(self):
        src = "def f(a, b, c, d, e, f2, g):\n    \"\"\"Doc.\"\"\"\n    return a\n"
        fs = gates_for(src)
        self.assertTrue(has(fs, "G7_COMPLEXITY_BUDGET", "warning"))

    def test_self_cls_not_counted(self):
        src = ("class C:\n"
               "    def m(self, a, b, c):\n"
               "        \"\"\"Doc.\"\"\"\n"
               "        return a\n")
        fs = gates_for(src)
        self.assertFalse(has(fs, "G7_COMPLEXITY_BUDGET", "warning"))


class SuppressionTests(unittest.TestCase):
    def test_line_ignore_suppresses_only_that_gate(self):
        src = ("def f(xs, ys):\n"
               "    for x in xs:\n"
               "        for y in ys:  # code-rigor: ignore[G1_NESTED_SCAN] bounded small fixture\n"
               "            print(x, y)\n")
        fs = code_rigor.apply_suppressions(
            code_rigor._python_gates(src, "x.py", dict(code_rigor.DEFAULT_CONFIG)), src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN"))

    def test_line_ignore_does_not_hide_other_gates(self):
        src = "API_KEY = 'sk-live-1234567890'  # code-rigor: ignore[G1_NESTED_SCAN] n/a\n"
        fs = code_rigor.apply_suppressions(
            code_rigor._python_gates(src, "x.py", dict(code_rigor.DEFAULT_CONFIG)), src)
        self.assertTrue(has(fs, "G5_SECRET_OR_UNSAFE", "error"))

    def test_file_ignore_suppresses_gate_everywhere(self):
        src = ("# code-rigor: ignore-file G1_NESTED_SCAN - generated matcher\n"
               "def f(xs, ys):\n"
               "    for x in xs:\n"
               "        for y in ys:\n"
               "            print(x, y)\n")
        fs = code_rigor.apply_suppressions(
            code_rigor._python_gates(src, "x.py", dict(code_rigor.DEFAULT_CONFIG)), src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN"))

    def test_suppression_applies_in_cli_file(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "gen.py"
            f.write_text("# code-rigor: ignore-file G1_NESTED_SCAN - generated\n"
                         "def f(xs, ys):\n    for x in xs:\n        for y in ys:\n            pass\n",
                         encoding="utf-8")
            p = subprocess.run([sys.executable, str(GATE), "check", str(f), "--format", "json"],
                               capture_output=True, text=True, timeout=60)
            data = json.loads(p.stdout)
            self.assertFalse(any(x["gate"] == "G1_NESTED_SCAN" for x in data["findings"]))


class CleanSnippetTests(unittest.TestCase):
    def test_modern_clean_function_zero_findings(self):
        src = (
            "from pathlib import Path\n"
            "\n"
            "def summarize(rows: list[dict[str, int]]) -> dict[str, int]:\n"
            "    \"\"\"Aggregate totals per key.\n"
            "\n"
            "    Pre: each row has 'k' (str) and 'v' (int). Post: sums by k.\n"
            "    \"\"\"\n"
            "    out: dict[str, int] = {}\n"
            "    for row in rows:\n"
            "        out[row['k']] = out.get(row['k'], 0) + row['v']\n"
            "    return out\n"
        )
        fs = gates_for(src)
        self.assertEqual([f for f in fs if f.severity == "error"], [])
        self.assertEqual(fs, [])

    def test_brace_empty_catch_error(self):
        fs = gates_for("try { work(); } catch (e) {}\n", ext=".js")
        self.assertTrue(has(fs, "G2_ERROR_SWALLOW", "error"))

    def test_brace_clean(self):
        fs = gates_for("for (const x of xs) { console.log(x); }\n", ext=".js")
        self.assertEqual(fs, [])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(GATE), *args], capture_output=True, text=True, timeout=60)

    def test_selftest_cli(self):
        p = self.run_cli("selftest")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("PASS", p.stdout)

    def test_list_cli(self):
        p = self.run_cli("list")
        self.assertEqual(p.returncode, 0)
        for g in ("G1_NESTED_SCAN", "G2_ERROR_SWALLOW", "G3_REGEX_NESTED", "G4_SQL_UNSAFE",
                  "G5_SECRET_OR_UNSAFE", "G6_CONTRACT_MISSING", "G7_COMPLEXITY_BUDGET"):
            self.assertIn(g, p.stdout)

    def test_json_output_and_exit_1_on_error(self):
        f = self.dir / "bad.py"
        f.write_text("def f(xs, ys):\n    for x in xs:\n        for y in ys:\n            print(x, y)\n", encoding="utf-8")
        p = self.run_cli("check", str(f), "--format", "json")
        self.assertEqual(p.returncode, 1)
        data = json.loads(p.stdout)
        self.assertGreaterEqual(data["summary"]["errors"], 1)
        self.assertTrue(data["findings"])
        self.assertTrue(data["next_action"].startswith("NEXT:"))
        self.assertTrue(all("fix" in x and "classic" in x for x in data["findings"]))

    def test_clean_file_exit_zero(self):
        f = self.dir / "ok.py"
        f.write_text('def add(a: int, b: int) -> int:\n    """Return a + b."""\n    return a + b\n', encoding="utf-8")
        p = self.run_cli("check", str(f))
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("0 error(s)", p.stdout)

    def test_strict_warning_fails(self):
        f = self.dir / "warn.py"
        f.write_text("P = '/home/user/data.csv'\n", encoding="utf-8")
        loose = self.run_cli("check", str(f))
        strict = self.run_cli("check", str(f), "--strict")
        self.assertEqual(loose.returncode, 0)
        self.assertEqual(strict.returncode, 1)

    def test_brief_limits_output(self):
        f = self.dir / "many.py"
        lines = []
        for i in range(8):
            lines.append(f"API_KEY_{i} = 'sk-live-1234567890abcdef'\n")
        f.write_text("".join(lines), encoding="utf-8")
        p = self.run_cli("check", str(f), "--brief")
        self.assertIn("more finding(s)", p.stdout)
        self.assertLess(p.stdout.count("ERROR G5"), 8)

    def test_agents_format(self):
        f = self.dir / "w.py"
        f.write_text("API_TOKEN = 'abcdef1234567890'\n", encoding="utf-8")
        p = self.run_cli("check", str(f), "--format", "agents")
        self.assertIn("AGENTS.md checklist", p.stdout)
        self.assertIn("- [ ]", p.stdout)

    def test_directory_scan_skips_venv(self):
        (self.dir / "pkg").mkdir()
        (self.dir / "pkg" / "a.py").write_text("API_TOKEN = 'abcdef1234567890'\n", encoding="utf-8")
        (self.dir / ".venv").mkdir()
        (self.dir / ".venv" / "b.py").write_text("API_TOKEN = 'abcdef1234567890'\n", encoding="utf-8")
        p = self.run_cli("check", str(self.dir), "--format", "json")
        data = json.loads(p.stdout)
        files = {x["file"] for x in data["findings"]}
        self.assertEqual(len(files), 1)
        self.assertIn("pkg", next(iter(files)))

    def test_missing_path_exit_2(self):
        p = self.run_cli("check", str(self.dir / "nope.py"))
        self.assertEqual(p.returncode, 2)

    def test_config_override(self):
        f = self.dir / "nested.py"
        f.write_text("def f(xs, ys):\n    for x in xs:\n        for y in ys:\n            print(x, y)\n", encoding="utf-8")
        cfg = self.dir / "cfg.json"
        cfg.write_text(json.dumps({"loop_depth_error": 3}), encoding="utf-8")
        p = self.run_cli("check", str(f), "--config", str(cfg))
        self.assertEqual(p.returncode, 0)  # G1 suppressed by threshold; only warnings remain
        data = json.loads(self.run_cli("check", str(f), "--config", str(cfg), "--format", "json").stdout)
        self.assertFalse(any(x["gate"] == "G1_NESTED_SCAN" for x in data["findings"]))

    def test_gate_is_read_only(self):
        f = self.dir / "ro.py"
        text = "API_TOKEN = 'abcdef1234567890'\n"
        f.write_text(text, encoding="utf-8")
        before = hashlib.sha256(f.read_bytes()).hexdigest()
        self.run_cli("check", str(f), "--format", "json")
        after = hashlib.sha256(f.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertEqual(f.read_text(encoding="utf-8"), text)

    def test_in_process_main_text(self):
        f = self.dir / "tiny.py"
        f.write_text("def f(xs, ys):\n    for x in xs:\n        for y in ys:\n            pass\n", encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = code_rigor.main(["check", str(f)])
        self.assertEqual(rc, 1)
        self.assertIn("NEXT:", buf.getvalue())


class V020DefaultExtensions(unittest.TestCase):
    """Field bug: directory mode silently skipped .mjs/.cjs/.mts/.cts files."""

    def test_default_extensions_cover_js_ts_module_family(self):
        for ext in (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".rs"):
            self.assertIn(ext, code_rigor.DEFAULT_CONFIG["extensions"])

    def test_directory_scan_checks_mjs_cjs_mts_cts(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("tool.mjs", "tool.cjs", "tool.mts", "tool.cts"):
                (Path(td) / name).write_text("try { work(); } catch (e) {}\n", encoding="utf-8")
            p = subprocess.run([sys.executable, str(GATE), "check", td, "--format", "json"],
                               capture_output=True, text=True, timeout=60)
            data = json.loads(p.stdout)
            self.assertEqual(data["files_checked"], 4)
            self.assertEqual({Path(x["file"]).name for x in data["findings"]},
                             {"tool.mjs", "tool.cjs", "tool.mts", "tool.cts"})


class V020BraceSingleLineLoop(unittest.TestCase):
    """Field bug: `for (...) { ... }` on one line leaked brace depth +1 into later lines."""

    def test_single_line_loop_does_not_leak_depth(self):
        src = ("for (const a of xs) { use(a); }\n"
               "for (const x of xs) {\n"
               "  for (const y of ys) {\n"
               "    use(x, y);\n"
               "  }\n"
               "}\n")
        g1 = [f for f in gates_for(src, ".mjs") if f.gate == "G1_NESTED_SCAN"]
        self.assertEqual(len(g1), 1)
        self.assertIn("2 levels deep", g1[0].message)

    def test_single_line_loop_before_single_loop_is_clean(self):
        src = "for (const a of xs) { use(a); }\nfor (const b of ys) { use(b); }\n"
        self.assertFalse(has(gates_for(src, ".mjs"), "G1_NESTED_SCAN"))

    def test_inline_nested_loops_on_one_line_error(self):
        src = "for (const x of xs) { for (const y of ys) { use(x, y); } }\n"
        g1 = [f for f in gates_for(src, ".js") if f.gate == "G1_NESTED_SCAN"]
        self.assertEqual(len(g1), 1)
        self.assertIn("2 levels deep", g1[0].message)

    def test_deadlock_shape_single_line_loop_then_two_deep(self):
        src = ("for (let i = 0; i < n; i++) { run(i); }\n"
               "for (const a of xs) {\n"
               "  for (const b of ys) {\n"
               "    work(a, b);\n"
               "  }\n"
               "}\n")
        g1 = [f for f in gates_for(src, ".mjs") if f.gate == "G1_NESTED_SCAN"]
        self.assertEqual(len(g1), 1)
        self.assertIn("2 levels deep", g1[0].message)

    def test_braces_inside_strings_and_comments_do_not_shift_depth(self):
        src = ("const u = \"https://example.com/{a}\";\n"
               "// for (const z of zs) {\n"
               "for (const x of xs) { use(x); }\n"
               "for (const a of xs) {\n"
               "  for (const b of ys) {\n"
               "    work(a, b);\n"
               "  }\n"
               "}\n")
        g1 = [f for f in gates_for(src, ".mjs") if f.gate == "G1_NESTED_SCAN"]
        self.assertEqual(len(g1), 1)
        self.assertIn("2 levels deep", g1[0].message)


class V020ConstantBoundedLoops(unittest.TestCase):
    """Field bug: fixed grids and O(V+E) adjacency walks were reported as O(n^2)."""

    def test_python_literal_grid_clean(self):
        src = ("def scan(xs):\n"
               "    out = []\n"
               "    for c in (0, 1, 2):\n"
               "        for m in xs:\n"
               "            out.append(c * m)\n"
               "    return out\n")
        self.assertFalse(has(gates_for(src), "G1_NESTED_SCAN", "error"))

    def test_python_named_constant_grid_clean(self):
        src = ("DOSE_GRID = (0.25, 0.5, 1.0)\n"
               "RHO_GRID = ['1/4', '1/2']\n"
               "def table():\n"
               "    rows = []\n"
               "    for d in DOSE_GRID:\n"
               "        for r in RHO_GRID:\n"
               "            rows.append((d, r))\n"
               "    return rows\n")
        self.assertFalse(has(gates_for(src), "G1_NESTED_SCAN", "error"))

    def test_python_local_constant_grid_clean(self):
        src = ("def table():\n"
               "    windows = (1, 2, 3)\n"
               "    for w in windows:\n"
               "        for tau in (0.1, 1.0, 10.0):\n"
               "            print(w, tau)\n")
        self.assertFalse(has(gates_for(src), "G1_NESTED_SCAN", "error"))

    def test_python_range_literal_inner_clean(self):
        src = "def f(xs):\n    for i in range(3):\n        for x in xs:\n            print(i, x)\n"
        self.assertFalse(has(gates_for(src), "G1_NESTED_SCAN", "error"))

    def test_python_quadratic_still_error(self):
        src = "def f(xs):\n    for x in xs:\n        for y in xs:\n            print(x, y)\n"
        self.assertTrue(has(gates_for(src), "G1_NESTED_SCAN", "error"))

    def test_python_range_of_input_still_error(self):
        src = "def f(n):\n    for i in range(n):\n        for j in range(i):\n            print(i, j)\n"
        self.assertTrue(has(gates_for(src), "G1_NESTED_SCAN", "error"))

    def test_python_adjacency_walk_clean(self):
        src = ("def reach(adj):\n"
               "    seen = set()\n"
               "    for eid, parents in adj.items():\n"
               "        for parent in parents:\n"
               "            seen.add(parent)\n"
               "    return seen\n")
        self.assertFalse(has(gates_for(src), "G1_NESTED_SCAN"))

    def test_python_same_iterable_nested_still_error(self):
        src = "def f(xs):\n    for a in xs:\n        for b in xs:\n            print(a, b)\n"
        self.assertTrue(has(gates_for(src), "G1_NESTED_SCAN", "error"))

    def test_python_shadowed_constant_is_not_assumed_constant(self):
        src = "GRID = [1, 2]\ndef f(GRID):\n    for a in GRID:\n        for b in GRID:\n            print(a, b)\n"
        self.assertTrue(has(gates_for(src), "G1_NESTED_SCAN", "error"))

    def test_python_generator_expressions_are_not_loops(self):
        src = ("def pairs(xs):\n"
               "    return [(a, b) for a in xs for b in xs]\n")
        self.assertFalse(has(gates_for(src), "G1_NESTED_SCAN"))

    def test_js_named_constant_grid_clean(self):
        src = ("const DOSE_GRID = [0.25, 0.5, 1.0];\n"
               "const RHO_GRID = [\"1/4\", \"1/2\"];\n"
               "for (const d of DOSE_GRID) {\n"
               "  for (const r of RHO_GRID) {\n"
               "    emit(d, r);\n"
               "  }\n"
               "}\n")
        self.assertFalse(has(gates_for(src, ".mjs"), "G1_NESTED_SCAN", "error"))

    def test_js_inline_literal_grid_clean(self):
        src = "for (const d of [0.25, 0.5]) { for (const r of [1, 2, 3]) { emit(d, r); } }\n"
        self.assertFalse(has(gates_for(src, ".mjs"), "G1_NESTED_SCAN", "error"))

    def test_js_classic_small_counter_clean(self):
        src = ("for (let i = 0; i < 3; i++) {\n"
               "  for (let j = 0; j < 4; j++) {\n"
               "    work(i, j);\n"
               "  }\n"
               "}\n")
        self.assertFalse(has(gates_for(src, ".js"), "G1_NESTED_SCAN", "error"))

    def test_js_classic_input_counter_still_error(self):
        src = ("for (let i = 0; i < n; i++) {\n"
               "  for (let j = 0; j < n; j++) {\n"
               "    work(i, j);\n"
               "  }\n"
               "}\n")
        self.assertTrue(has(gates_for(src, ".js"), "G1_NESTED_SCAN", "error"))

    def test_js_row_then_cell_walk_clean(self):
        src = ("for (const row of rows) {\n"
               "  for (const cell of row) {\n"
               "    work(cell);\n"
               "  }\n"
               "}\n")
        self.assertFalse(has(gates_for(src, ".js"), "G1_NESTED_SCAN"))

    def test_js_same_array_nested_still_error(self):
        src = ("for (const a of xs) {\n"
               "  for (const b of xs) {\n"
               "    work(a, b);\n"
               "  }\n"
               "}\n")
        self.assertTrue(has(gates_for(src, ".js"), "G1_NESTED_SCAN", "error"))

    def test_js_object_values_constant_clean(self):
        src = "const GRID = { a: 1, b: 2 };\nfor (const k of Object.keys(GRID)) {\n  for (const j of Object.keys(GRID)) {\n    work(k, j);\n  }\n}\n"
        self.assertFalse(has(gates_for(src, ".js"), "G1_NESTED_SCAN", "error"))


class V020InlineIgnoreScope(unittest.TestCase):
    """Field bug: an inline ignore on the outer loop line did not silence the inner-line finding."""

    def test_python_ignore_on_outer_loop_header_covers_inner_line(self):
        src = ("def f(xs):\n"
               "    for a in xs:  # code-rigor: ignore[G1_NESTED_SCAN] input sized but bounded by design\n"
               "        for b in xs:\n"
               "            print(a, b)\n")
        raw = code_rigor._python_gates(src, "x.py", dict(code_rigor.DEFAULT_CONFIG))
        self.assertFalse(has(code_rigor.apply_suppressions(raw, src), "G1_NESTED_SCAN"))

    def test_python_ignore_on_inner_loop_header_still_works(self):
        src = ("def f(xs):\n"
               "    for a in xs:\n"
               "        for b in xs:  # code-rigor: ignore[G1_NESTED_SCAN] reason\n"
               "            print(a, b)\n")
        raw = code_rigor._python_gates(src, "x.py", dict(code_rigor.DEFAULT_CONFIG))
        self.assertFalse(has(code_rigor.apply_suppressions(raw, src), "G1_NESTED_SCAN"))

    def test_python_ignore_for_other_gate_does_not_apply(self):
        src = ("def f(xs):\n"
               "    for a in xs:  # code-rigor: ignore[G5_SECRET_OR_UNSAFE] wrong gate\n"
               "        for b in xs:\n"
               "            print(a, b)\n")
        raw = code_rigor._python_gates(src, "x.py", dict(code_rigor.DEFAULT_CONFIG))
        self.assertTrue(has(code_rigor.apply_suppressions(raw, src), "G1_NESTED_SCAN", "error"))

    def test_python_ignore_does_not_leak_to_unrelated_loop(self):
        src = ("def f(xs, ys):\n"
               "    for a in xs:  # code-rigor: ignore[G1_NESTED_SCAN] this loop only\n"
               "        print(a)\n"
               "    for c in ys:\n"
               "        for d in ys:\n"
               "            print(c, d)\n")
        raw = code_rigor._python_gates(src, "x.py", dict(code_rigor.DEFAULT_CONFIG))
        self.assertTrue(has(code_rigor.apply_suppressions(raw, src), "G1_NESTED_SCAN", "error"))

    def test_js_ignore_on_outer_loop_header_covers_inner_line(self):
        src = ("for (const d of DOSE) {  // code-rigor: ignore[G1_NESTED_SCAN] bounded lens table\n"
               "  for (const r of RHO) {\n"
               "    emit(d, r);\n"
               "  }\n"
               "}\n")
        raw = code_rigor._brace_language_gates(src, "sample.mjs", dict(code_rigor.DEFAULT_CONFIG))
        self.assertFalse(has(code_rigor.apply_suppressions(raw, src), "G1_NESTED_SCAN"))

    def test_js_ignore_on_previous_line_is_not_inline_scope(self):
        src = ("// code-rigor: ignore[G1_NESTED_SCAN] not on a loop header\n"
               "for (const d of DOSE) {\n"
               "  for (const r of RHO) {\n"
               "    emit(d, r);\n"
               "  }\n"
               "}\n")
        raw = code_rigor._brace_language_gates(src, "sample.mjs", dict(code_rigor.DEFAULT_CONFIG))
        self.assertTrue(has(code_rigor.apply_suppressions(raw, src), "G1_NESTED_SCAN", "error"))

    def test_related_lines_not_serialized_to_json(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "nested.py"
            f.write_text("def f(xs):\n    for a in xs:\n        for b in xs:\n            print(a, b)\n", encoding="utf-8")
            p = subprocess.run([sys.executable, str(GATE), "check", str(f), "--format", "json"],
                               capture_output=True, text=True, timeout=60)
            data = json.loads(p.stdout)
            for finding in data["findings"]:
                self.assertNotIn("related_lines", finding)
                self.assertNotIn("related_lines", finding)


class V020RustBraceSupport(unittest.TestCase):
    """Field check: Rust (.rs) stays a first-class brace-language extension."""

    def test_rust_ext_in_defaults(self):
        self.assertIn(".rs", code_rigor.DEFAULT_CONFIG["extensions"])

    def test_rust_nested_loops_error(self):
        src = ("fn f(xs: &[i64]) {\n"
               "    for x in xs {\n"
               "        for y in xs {\n"
               "            work(x, y);\n"
               "        }\n"
               "    }\n"
               "}\n")
        self.assertTrue(has(gates_for(src, ".rs"), "G1_NESTED_SCAN", "error"))

    def test_rust_constant_range_grid_clean(self):
        src = ("fn f() {\n"
               "    for i in 0..3 {\n"
               "        for j in 0..=2 {\n"
               "            work(i, j);\n"
               "        }\n"
               "    }\n"
               "}\n")
        self.assertFalse(has(gates_for(src, ".rs"), "G1_NESTED_SCAN", "error"))

    def test_rust_const_array_grid_clean(self):
        src = ("const GRID: [f64; 2] = [0.25, 0.5];\n"
               "fn f() {\n"
               "    for d in GRID {\n"
               "        for r in [1, 2, 3].iter() {\n"
               "            work(d, r);\n"
               "        }\n"
               "    }\n"
               "}\n")
        self.assertFalse(has(gates_for(src, ".rs"), "G1_NESTED_SCAN", "error"))

    def test_rust_ignore_comment_on_outer_loop(self):
        src = ("fn f(xs: &[i64]) {\n"
               "    for x in xs { // code-rigor: ignore[G1_NESTED_SCAN] small fixed table\n"
               "        for y in xs {\n"
               "            work(x, y);\n"
               "        }\n"
               "    }\n"
               "}\n")
        raw = code_rigor._brace_language_gates(src, "sample.rs", dict(code_rigor.DEFAULT_CONFIG))
        self.assertFalse(has(code_rigor.apply_suppressions(raw, src), "G1_NESTED_SCAN"))

    def test_rust_single_line_loop_balanced(self):
        src = "fn f(xs: &[i64]) { for x in xs { work(x); } }\nfn g(xs: &[i64], ys: &[i64]) {\n    for x in xs {\n        for y in ys {\n            work(x, y);\n        }\n    }\n}\n"
        g1 = [f for f in gates_for(src, ".rs") if f.gate == "G1_NESTED_SCAN"]
        self.assertEqual(len(g1), 1)
        self.assertIn("2 levels deep", g1[0].message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
