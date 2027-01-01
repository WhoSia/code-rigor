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
import unicodedata
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "gates" / "code_rigor.py"
G8_FIXTURES = ROOT / "tests" / "fixtures" / "g8"
sys.path.insert(0, str(ROOT / "gates"))
import code_rigor  # noqa: E402
import tree_entropy  # noqa: E402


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

    def test_loop_inside_match_case_inside_loop_error(self):
        src = ("def f(xs, ys):\n"
               "    for x in xs:\n"
               "        match x:\n"
               "            case 1:\n"
               "                for y in ys:\n"
               "                    print(y)\n")
        fs = gates_for(src)
        errors = [f for f in fs if f.gate == "G1_NESTED_SCAN" and f.severity == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("2 levels deep", errors[0].message)

    def test_loops_in_sibling_match_cases_are_not_nested(self):
        src = ("def f(xs, ys, zs):\n"
               "    match xs:\n"
               "        case 1:\n"
               "            for a in ys:\n"
               "                print(a)\n"
               "        case 2:\n"
               "            for b in zs:\n"
               "                print(b)\n")
        fs = gates_for(src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN", "error"))

    def test_constant_grid_inside_match_case_is_clean(self):
        src = ("def f(xs):\n"
               "    for x in xs:\n"
               "        match x:\n"
               "            case 1:\n"
               "                for i in range(3):\n"
               "                    print(i)\n")
        fs = gates_for(src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN"))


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

    def test_multiline_delete_with_where_is_clean(self):
        src = ('def f(cur):\n'
               '    """Doc."""\n'
               '    cur.execute("""DELETE FROM t\nWHERE id = ?""", (1,))\n')
        fs = gates_for(src)
        self.assertFalse(has(fs, "G4_SQL_UNSAFE"))

    def test_multiline_delete_without_where_error(self):
        src = ('def f(cur):\n'
               '    """Doc."""\n'
               '    cur.execute("""DELETE FROM t\nORDER BY id""")\n')
        fs = gates_for(src)
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "error"))

    def test_multiline_select_star_warning(self):
        src = 'def f(cur):\n    """Doc."""\n    q = "SELECT *\\nFROM t\\nWHERE id = ?"\n'
        fs = gates_for(src)
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "warning"))

    def test_sql_file_multiline_statement_judged_as_one_unit(self):
        clean = gates_for("DELETE FROM users\nWHERE id = 1;\n", ext=".sql")
        self.assertEqual(clean, [])
        dirty = gates_for("UPDATE users\nSET name = 'x';\n", ext=".sql")
        self.assertTrue(has(dirty, "G4_SQL_UNSAFE", "error"))
        star = gates_for("SELECT *\nFROM users;\n", ext=".sql")
        self.assertTrue(has(star, "G4_SQL_UNSAFE", "warning"))

    def test_sql_file_two_statements_on_one_line(self):
        fs = gates_for("DELETE FROM a; SELECT * FROM b;\n", ext=".sql")
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "error"))
        self.assertTrue(has(fs, "G4_SQL_UNSAFE", "warning"))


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

    def test_js_regex_exec_is_not_dynamic_eval(self):
        for line in ("const m = re.exec(line);\n", "const m = /ab/.exec(line);\n"):
            fs = gates_for(line, ext=".ts" if "re.exec" in line else ".js")
            self.assertFalse(has(fs, "G5_SECRET_OR_UNSAFE"), line)

    def test_js_bare_eval_still_error(self):
        fs = gates_for("const v = eval(expr);\n", ext=".js")
        self.assertTrue(has(fs, "G5_SECRET_OR_UNSAFE", "error"))
        self.assertEqual(len([f for f in fs if f.gate == "G5_SECRET_OR_UNSAFE"]), 1)

    def test_js_literal_eval_is_clean(self):
        fs = gates_for("const v = eval('1 + 1');\n", ext=".js")
        self.assertFalse(has(fs, "G5_SECRET_OR_UNSAFE"))

    def test_non_js_member_exec_still_error(self):
        fs = gates_for("Process p = Runtime.getRuntime().exec(cmd);\n", ext=".java")
        self.assertTrue(has(fs, "G5_SECRET_OR_UNSAFE", "error"))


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

    def test_nested_function_is_reported_once(self):
        src = ("def outer(a):\n"
               "    \"\"\"Doc.\"\"\"\n"
               "    def mid(b):\n"
               "        def inner(c, d, e, f2, g, h, i, j):\n"
               "            return c\n"
               "        return inner\n"
               "    return mid\n")
        fs = gates_for(src)
        inner = [f for f in fs if "`inner`" in f.message]
        self.assertEqual(len(inner), 1)
        self.assertEqual(inner[0].gate, "G7_COMPLEXITY_BUDGET")

    def test_triple_nested_function_visit_is_linear(self):
        src = ("def a1(x):\n"
               "    \"\"\"Doc.\"\"\"\n"
               "    def a2(x, y, z, p, q, r, s, t):\n"
               "        def a3(x, y, z, p, q, r, s, t):\n"
               "            def a4(x, y, z, p, q, r, s, t):\n"
               "                return x\n"
               "            return a4\n"
               "        return a3\n"
               "    return a2\n")
        fs = gates_for(src)
        for name in ("a2", "a3", "a4"):
            hits = [f for f in fs if f"`{name}`" in f.message]
            self.assertEqual(len(hits), 1, name)

    def test_self_cls_not_counted(self):
        src = ("class C:\n"
               "    def m(self, a, b, c):\n"
               "        \"\"\"Doc.\"\"\"\n"
               "        return a\n")
        fs = gates_for(src)
        self.assertFalse(has(fs, "G7_COMPLEXITY_BUDGET", "warning"))

    def test_elif_ladder_is_one_nesting_level(self):
        src = ("def f(x):\n"
               "    \"\"\"Doc.\"\"\"\n"
               "    if x == 1:\n"
               "        a = 1\n"
               "    elif x == 2:\n"
               "        a = 2\n"
               "    elif x == 3:\n"
               "        a = 3\n"
               "    elif x == 4:\n"
               "        a = 4\n"
               "    elif x == 5:\n"
               "        a = 5\n"
               "    else:\n"
               "        a = 0\n"
               "    return a\n")
        fs = gates_for(src)
        self.assertFalse(has(fs, "G7_COMPLEXITY_BUDGET", "warning"))

    def test_if_nested_in_elif_body_still_warns(self):
        src = ("def f(a, b, c, d, e):\n"
               "    \"\"\"Doc.\"\"\"\n"
               "    if a:\n"
               "        return 0\n"
               "    elif b:\n"
               "        if c:\n"
               "            if d:\n"
               "                if e:\n"
               "                    if a:\n"
               "                        return 1\n"
               "    return 0\n")
        fs = gates_for(src)
        self.assertTrue(has(fs, "G7_COMPLEXITY_BUDGET", "warning"))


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


class GateG8TreeEntropy(unittest.TestCase):
    """G8_TREE_ENTROPY: directory/archive layout, NFD drift and scan-duplicate metadata (check-tree)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(GATE), *args], capture_output=True, text=True, timeout=60)

    def make_tree(self, names: list[str]) -> Path:
        for name in names:
            p = self.dir / name
            if name.endswith("/"):
                p.mkdir(parents=True, exist_ok=True)
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x", encoding="utf-8")
        return self.dir

    def dir_findings(self) -> list[code_rigor.Finding]:
        cfg = dict(code_rigor.DEFAULT_CONFIG)
        entries = tree_entropy.collect_tree(str(self.dir), cfg)
        return tree_entropy.tree_findings(entries, str(self.dir), cfg)

    def manifest_findings(self, manifest: object) -> list[code_rigor.Finding]:
        cfg = dict(code_rigor.DEFAULT_CONFIG)
        return tree_entropy.tree_findings(tree_entropy.manifest_entries(manifest), "TEST", cfg)

    @staticmethod
    def text_of(findings: list[code_rigor.Finding]) -> str:
        return "\n".join(f.message for f in findings)

    # --- directory mode

    def test_root_fanout_overflow_error(self):
        self.make_tree(["00_INDEX.md"] + [f"note_{i:02d}.txt" for i in range(15)])
        fs = self.dir_findings()
        self.assertTrue(has(fs, "G8_TREE_ENTROPY", "error"))
        self.assertIn("fan-out 16", self.text_of(fs))

    def test_root_fanout_at_budget_is_clean(self):
        self.make_tree(["00_INDEX.md"] + [f"n{i:02d}.txt" for i in range(14)])
        self.assertEqual(self.dir_findings(), [])

    def test_missing_entry_point_error(self):
        self.make_tree(["notes.md", "01_ACTIVE/plan.md"])
        fs = self.dir_findings()
        self.assertTrue(has(fs, "G8_TREE_ENTROPY", "error"))
        self.assertIn("no canonical entry point", self.text_of(fs))

    def test_readme_and_start_here_count_as_entry_points(self):
        self.make_tree(["README.md", "01_ACTIVE/plan.md"])
        self.assertNotIn("entry point", self.text_of(self.dir_findings()))
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.make_tree(["00_START_HERE.txt"])
        self.assertNotIn("entry point", self.text_of(self.dir_findings()))

    def test_sibling_duplicate_archive_buckets_error(self):
        self.make_tree(["00_INDEX.md", "80_ARCHIVE/old_log.txt", "90_OLD_ARCHIVE/legacy_log.txt"])
        fs = self.dir_findings()
        self.assertTrue(has(fs, "G8_TREE_ENTROPY", "error"))
        self.assertIn("archive buckets coexist", self.text_of(fs))

    def test_single_archive_bucket_is_clean(self):
        self.make_tree(["00_INDEX.md", "01_ACTIVE/a.md", "90_ARCHIVE/2025/old.md"])
        self.assertEqual(self.dir_findings(), [])

    def test_duplicate_filename_across_directories_warning(self):
        self.make_tree(["00_INDEX.md", "01_ACTIVE/notes.pdf", "02_EVIDENCE/notes.pdf"])
        fs = self.dir_findings()
        self.assertEqual(len(fs), 1)
        self.assertEqual(fs[0].severity, "warning")
        self.assertIn("duplicate filename 'notes.pdf' in 2 directories", fs[0].message)

    def test_case_collision_in_same_directory_error(self):
        self.make_tree(["00_INDEX.md", "01_ACTIVE/Report.pdf", "01_ACTIVE/report.pdf"])
        fs = self.dir_findings()
        self.assertEqual(len(fs), 1)
        self.assertEqual(fs[0].severity, "error")
        self.assertIn("NFC+casefold key", fs[0].message)

    def test_nfd_korean_filename_drift_error(self):
        nfd = unicodedata.normalize("NFD", "미적1 쎈.pdf")
        self.assertNotEqual(nfd, unicodedata.normalize("NFC", nfd))
        self.make_tree(["00_INDEX.md", "01_ACTIVE/" + nfd])
        fs = self.dir_findings()
        self.assertTrue(has(fs, "G8_TREE_ENTROPY", "error"))
        self.assertIn("NFD Jamo-decomposed", self.text_of(fs))
        self.assertIn(unicodedata.normalize("NFC", nfd), self.text_of(fs))

    def test_nfc_korean_filename_is_clean(self):
        self.make_tree(["00_INDEX.md", "01_ACTIVE/" + unicodedata.normalize("NFC", "미적1 쎈.pdf")])
        self.assertEqual(self.dir_findings(), [])

    def test_canonical_entry_names_are_not_duplicate_warnings(self):
        self.make_tree(["README.md", "01_ACTIVE/README.md", "02_EVIDENCE/README.md"])
        self.assertEqual(self.dir_findings(), [])

    # --- manifest mode

    def test_manifest_nested_tree_shape(self):
        children = [{"name": "00_INDEX.md", "type": "file"}]
        children += [{"name": f"x{i:02d}.txt", "type": "file"} for i in range(15)]
        fs = self.manifest_findings({"tree": {"name": "LAB", "children": children}})
        self.assertIn("fan-out 16", self.text_of(fs))
        self.assertNotIn("entry point", self.text_of(fs))

    def test_manifest_flat_entries_imply_parent_dirs(self):
        fs = self.manifest_findings({"entries": ["notes.txt", "80_ARCHIVE/a.txt", "90_OLD_ARCHIVE/b.txt"]})
        text = self.text_of(fs)
        self.assertIn("no canonical entry point", text)
        self.assertIn("archive buckets coexist", text)

    def test_manifest_scan_duplicate_same_page_count_warning(self):
        fs = self.manifest_findings({"entries": [
            {"path": "00_INDEX.md"},
            {"path": "02_EVIDENCE/a.pdf", "md5": "a" * 32, "page_count": 12, "title": "Algebra"},
            {"path": "02_EVIDENCE/b.pdf", "md5": "b" * 32, "page_count": 12, "title": "Geometry"},
        ]})
        scan = [f for f in fs if "different md5" in f.message]
        self.assertEqual(len(scan), 1)
        self.assertEqual(scan[0].severity, "warning")
        self.assertIn("page_count=12", scan[0].message)
        for token in ("page_count", "perceptual_hash", "dHash/pHash", "sample_ocr_digest"):
            self.assertIn(token, scan[0].fix)

    def test_manifest_scan_duplicate_similar_title_warning(self):
        fs = self.manifest_findings({"entries": [
            {"path": "00_INDEX.md"},
            {"path": "01_ACTIVE/하이탑 통합과학 2권 (교사용).pdf", "md5": "c" * 32, "page_count": 300,
             "title": "하이탑 통합과학 2권 (교사용)"},
            {"path": "01_ACTIVE/하이탑 통합과학 2권 스캔본.pdf", "md5": "d" * 32, "page_count": 280,
             "title": "하이탑 통합과학 2권 스캔본"},
        ]})
        scan = [f for f in fs if "different md5" in f.message]
        self.assertEqual(len(scan), 1)
        self.assertIn("title~", scan[0].message)

    def test_manifest_identical_md5_is_not_flagged(self):
        fs = self.manifest_findings({"entries": [
            {"path": "00_INDEX.md"},
            {"path": "02_EVIDENCE/a.pdf", "md5": "e" * 32, "page_count": 5, "title": "Same"},
            {"path": "02_EVIDENCE/b.pdf", "md5": "e" * 32, "page_count": 5, "title": "Same"},
        ]})
        self.assertNotIn("different md5", self.text_of(fs))

    def test_manifest_phash_and_ocr_prove_different_documents(self):
        fs = self.manifest_findings({"entries": [
            {"path": "00_INDEX.md"},
            {"path": "02_EVIDENCE/a.pdf", "md5": "1" * 32, "page_count": 8, "title": "Alpha",
             "perceptual_hash": "ph_aaa", "sample_ocr_digest": "ocr_aaa"},
            {"path": "02_EVIDENCE/b.pdf", "md5": "2" * 32, "page_count": 8, "title": "Omega",
             "perceptual_hash": "ph_bbb", "sample_ocr_digest": "ocr_bbb"},
        ]})
        self.assertNotIn("different md5", self.text_of(fs))

    def test_manifest_different_pages_and_title_not_flagged(self):
        fs = self.manifest_findings({"entries": [
            {"path": "00_INDEX.md"},
            {"path": "02_EVIDENCE/a.pdf", "md5": "3" * 32, "page_count": 4, "title": "Alpha"},
            {"path": "02_EVIDENCE/b.pdf", "md5": "4" * 32, "page_count": 9, "title": "Omega"},
        ]})
        self.assertNotIn("different md5", self.text_of(fs))

    def test_manifest_scan_pair_emitted_once_across_buckets(self):
        fs = self.manifest_findings({"entries": [
            {"path": "00_INDEX.md"},
            {"path": "02_EVIDENCE/a.pdf", "md5": "5" * 32, "page_count": 6, "title": "Same title"},
            {"path": "02_EVIDENCE/b.pdf", "md5": "6" * 32, "page_count": 6, "title": "Same title"},
        ]})
        self.assertEqual(len([f for f in fs if "different md5" in f.message]), 1)

    # --- fixtures

    def test_fixture_clean_manifest_has_no_findings(self):
        p = self.run_cli("check-tree", str(G8_FIXTURES / "lab_clean.json"), "--format", "json")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        data = json.loads(p.stdout)
        self.assertEqual(data["summary"], {"errors": 0, "warnings": 0})
        self.assertEqual(data["findings"], [])

    def test_fixture_messy_manifest_reports_every_subcheck(self):
        cfg = dict(code_rigor.DEFAULT_CONFIG)
        entries = tree_entropy.load_manifest(str(G8_FIXTURES / "lab_messy.json"))
        fs = tree_entropy.tree_findings(entries, "lab_messy.json", cfg)
        text = self.text_of(fs)
        for needle in ("fan-out 16", "no canonical entry point", "archive buckets coexist",
                       "NFD Jamo-decomposed", "NFC+casefold key", "duplicate filename",
                       "title~", "page_count=12"):
            self.assertIn(needle, text)
        self.assertEqual(sum(f.severity == "error" for f in fs), 5)
        self.assertEqual(sum(f.severity == "warning" for f in fs), 3)

    # --- CLI contract

    def test_cli_check_tree_clean_exit_0_json_contract(self):
        self.make_tree(["00_INDEX.md", "01_ACTIVE/a.md", "90_ARCHIVE/old.md"])
        p = self.run_cli("check-tree", str(self.dir), "--format", "json")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        data = json.loads(p.stdout)
        for key in ("tool", "version", "files_checked", "summary", "findings", "next_action"):
            self.assertIn(key, data)
        self.assertEqual(data["tool"], "code-rigor")
        self.assertEqual(data["files_checked"], 3)
        self.assertEqual(data["findings"], [])
        self.assertTrue(data["next_action"].startswith("NEXT:"))

    def test_cli_check_tree_error_exit_1_and_json_finding_contract(self):
        p = self.run_cli("check-tree", str(G8_FIXTURES / "lab_messy.json"), "--format", "json")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        data = json.loads(p.stdout)
        self.assertGreaterEqual(data["summary"]["errors"], 4)
        self.assertGreaterEqual(data["summary"]["warnings"], 2)
        for f in data["findings"]:
            self.assertEqual(set(f), {"gate", "severity", "file", "line", "message", "fix", "classic"})
            self.assertEqual(f["gate"], "G8_TREE_ENTROPY")
            self.assertGreaterEqual(f["line"], 1)
            self.assertTrue(f["fix"])
            self.assertTrue(f["classic"])
        self.assertIn("check-tree", data["next_action"])

    def test_cli_check_tree_text_output_has_fix_and_next(self):
        self.make_tree(["notes.md", "01_ACTIVE/" + unicodedata.normalize("NFD", "미적1 쎈.pdf")])
        p = self.run_cli("check-tree", str(self.dir))
        self.assertEqual(p.returncode, 1)
        self.assertIn("G8_TREE_ENTROPY", p.stdout)
        self.assertIn("FIX:", p.stdout)
        self.assertIn("NEXT:", p.stdout)

    def test_cli_check_tree_manifest_flag_and_positional(self):
        clean = str(G8_FIXTURES / "lab_clean.json")
        self.assertEqual(self.run_cli("check-tree", clean).returncode, 0)
        self.assertEqual(self.run_cli("check-tree", "--manifest", clean).returncode, 0)
        self.assertEqual(self.run_cli("check-tree", "--manifest", str(G8_FIXTURES / "lab_messy.json")).returncode, 1)

    def test_cli_check_tree_agents_format(self):
        p = self.run_cli("check-tree", str(G8_FIXTURES / "lab_messy.json"), "--format", "agents")
        self.assertEqual(p.returncode, 1)
        self.assertIn("AGENTS.md checklist", p.stdout)
        self.assertIn("G8_TREE_ENTROPY", p.stdout)

    def test_cli_check_tree_missing_path_exit_2(self):
        self.assertEqual(self.run_cli("check-tree", str(self.dir / "nope")).returncode, 2)

    def test_cli_check_tree_bad_manifest_exit_2(self):
        bad = self.dir / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.run_cli("check-tree", str(bad)).returncode, 2)

    def test_cli_check_tree_max_fanout_override(self):
        self.make_tree(["00_INDEX.md", "01_ACTIVE/a.md", "02_EVIDENCE/b.md", "90_ARCHIVE/c.md"])
        self.assertEqual(self.run_cli("check-tree", str(self.dir)).returncode, 0)
        self.assertEqual(self.run_cli("check-tree", str(self.dir), "--max-fanout", "3").returncode, 1)

    def test_cli_list_includes_g8_and_check_does_not_emit_tree_gate(self):
        p = self.run_cli("list")
        self.assertIn("G8_TREE_ENTROPY", p.stdout)
        self.make_tree(["notes.md"])
        q = self.run_cli("check", str(self.dir), "--format", "json")
        data = json.loads(q.stdout)
        self.assertFalse(any(f["gate"] == "G8_TREE_ENTROPY" for f in data["findings"]))

    def test_check_tree_is_read_only(self):
        self.make_tree(["00_INDEX.md", "01_ACTIVE/notes.pdf"])
        before = sorted((p.relative_to(self.dir).as_posix(), p.read_bytes()) for p in self.dir.rglob("*") if p.is_file())
        self.run_cli("check-tree", str(self.dir), "--format", "json")
        after = sorted((p.relative_to(self.dir).as_posix(), p.read_bytes()) for p in self.dir.rglob("*") if p.is_file())
        self.assertEqual(before, after)


class Q456EdgeRegression(unittest.TestCase):
    """Edge false-positive / bypass regressions fixed in Q456."""

    def test_g1_module_level_set_constant_membership_is_clean(self):
        src = ('ALLOWED = {"a", "b"}\n'
               'def f(xs):\n'
               '    out = []\n'
               '    for x in xs:\n'
               '        if x in ALLOWED:\n'
               '            out.append(x)\n'
               '    return out\n')
        fs = gates_for(src)
        self.assertFalse(has(fs, "G1_NESTED_SCAN"))

    def test_g1_module_level_list_constant_membership_still_warns(self):
        src = ('ORDER = ["a", "b"]\n'
               'def f(xs):\n'
               '    out = []\n'
               '    for x in xs:\n'
               '        if x in ORDER:\n'
               '            out.append(x)\n'
               '    return out\n')
        fs = gates_for(src)
        self.assertTrue(has(fs, "G1_NESTED_SCAN", "warning"))

    def test_g4_prose_delete_from_is_not_sql(self):
        src = 'def f():\n    raise ValueError("Cannot delete from a read-only cache")\n'
        self.assertFalse(has(gates_for(src), "G4_SQL_UNSAFE"))

    def test_g4_prose_update_set_is_not_sql(self):
        src = 'def f():\n    log("failed to update set of rows")\n'
        self.assertFalse(has(gates_for(src), "G4_SQL_UNSAFE"))

    def test_g4_statement_after_semicolon_still_error(self):
        src = "Q = 'SELECT 1; DELETE FROM users'\n"
        self.assertTrue(has(gates_for(src), "G4_SQL_UNSAFE", "error"))

    def test_g5_secret_assigned_to_attribute_error(self):
        src = ('class C:\n'
               '    def __init__(self):\n'
               '        self.api_key = "sk-live-1234567890abcdef"\n')
        self.assertTrue(has(gates_for(src), "G5_SECRET_OR_UNSAFE", "error"))

    def test_g5_secret_assigned_to_string_subscript_error(self):
        src = 'def f(cfg):\n    cfg["api_key"] = "sk-live-1234567890abcdef"\n'
        self.assertTrue(has(gates_for(src), "G5_SECRET_OR_UNSAFE", "error"))

    def test_g5_placeholder_attribute_secret_clean(self):
        src = 'class C:\n    pass\nC.api_key = "changeme"\n'
        self.assertFalse(has(gates_for(src), "G5_SECRET_OR_UNSAFE", "error"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
