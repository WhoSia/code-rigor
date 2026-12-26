#!/usr/bin/env python3
"""code_rigor.py — deterministic, zero-token anti-vibe-coding gates for coding agents.

Stdlib only (Python 3.10+). Read-only: never edits the files it inspects.

Usage
-----
    python3 gates/code_rigor.py check PATH [PATH ...] [--format text|json|agents]
                                           [--brief] [--strict] [--config FILE]
    python3 gates/code_rigor.py list
    python3 gates/code_rigor.py selftest

Exit codes
----------
    0  no errors (warnings allowed unless --strict)
    1  at least one error, or a warning under --strict
    2  usage / IO error

Each finding points at a line and carries one-line `fix` and a classic CS source.
Gate catalogue: G1_NESTED_SCAN, G2_ERROR_SWALLOW, G3_REGEX_NESTED,
G4_SQL_UNSAFE, G5_SECRET_OR_UNSAFE, G6_CONTRACT_MISSING, G7_COMPLEXITY_BUDGET.
"""
# code-rigor: ignore-file G1_NESTED_SCAN — walks the AST of one source file (bounded by file size, not user input).
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from dataclasses import dataclass, asdict, field
from typing import Any, Iterable

VERSION = "0.1.0"
TOOL = "code-rigor"

DEFAULT_CONFIG: dict[str, Any] = {
    "max_function_lines": 50,
    "max_nesting_depth": 4,
    "max_params": 6,
    "loop_depth_error": 2,
    "min_secret_length": 8,
    "brief_limit": 5,
    "text_limit": 25,
    "skip_dirs": [".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", ".mypy_cache", ".pytest_cache"],
    "extensions": [".py", ".sql", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".go", ".rs", ".java", ".kt", ".rb", ".c", ".h", ".cpp", ".hpp", ".cs", ".sh"],
}

GATES: dict[str, dict[str, str]] = {
    "G1_NESTED_SCAN": {
        "title": "Nested scan / quadratic or worse loop",
        "classic": "Dijkstra (1959) A Note on Two Problems in Connexion with Graphs; Cormen et al. (2022) Introduction to Algorithms 4e, ch.1-2",
        "rule": "State worst-case complexity; a loop over a collection must not contain a linear scan of the same or another unbounded collection.",
    },
    "G2_ERROR_SWALLOW": {
        "title": "Swallowed exception / error path hidden",
        "classic": "Saltzer & Schroeder (1975) The Protection of Information in Computer Systems (fail-safe defaults); Lamport (1978) Time, Clocks",
        "rule": "Never swallow an error with pass/continue; catch the narrowest type, log context, and re-raise or return an explicit failure.",
    },
    "G3_REGEX_NESTED": {
        "title": "Catastrophic-backtracking regex on nested structure",
        "classic": "Chomsky (1959) On Certain Formal Properties of Grammars; Ford (2004) Parsing Expression Grammars; Knuth (1965) On the Translation of Languages from Left to Right",
        "rule": "No quantified group containing a quantifier; no regex for nested delimiters/HTML/JSON — use a grammar-based parser or a stack.",
    },
    "G4_SQL_UNSAFE": {
        "title": "Unsafe or unparameterized SQL",
        "classic": "Codd (1970) A Relational Model of Data for Large Shared Data Banks; Chamberlin & Boyce (1974) SEQUEL; Selinger et al. (1979) Access Path Selection",
        "rule": "Parameterize every value; never interpolate SQL; destructive statements carry an explicit WHERE; list columns instead of SELECT *.",
    },
    "G5_SECRET_OR_UNSAFE": {
        "title": "Hard-coded secret, user path, or unsafe default",
        "classic": "Saltzer & Schroeder (1975) The Protection of Information in Computer Systems (least privilege, fail-safe defaults); Thompson (1984) Reflections on Trusting Trust",
        "rule": "Secrets come from the environment/vault; no personal absolute paths; verify TLS; no shell=True on built strings; no eval/exec of input.",
    },
    "G6_CONTRACT_MISSING": {
        "title": "Public function has no contract (pre/post/invariant)",
        "classic": "Hoare (1969) An Axiomatic Basis for Computer Programming; Floyd (1967) Assigning Meanings to Programs; Meyer (1992) Applying Design by Contract",
        "rule": "Every public function states pre/postconditions: docstring plus asserts/raises and type hints. A contract is written before the body.",
    },
    "G7_COMPLEXITY_BUDGET": {
        "title": "Oversized function / deep nesting / too many parameters",
        "classic": "Parnas (1972) On the Criteria To Be Used in Decomposing Systems into Modules; Brooks (1987) No Silver Bullet; Ousterhout (2018) A Philosophy of Software Design",
        "rule": "Keep functions small and deep-nesting bounded; split along information-hiding boundaries, not arbitrary lines.",
    },
}

SEVERITY_ORDER = {"error": 0, "warning": 1}

# ---------------------------------------------------------------- utilities

@dataclass
class Finding:
    gate: str
    severity: str
    file: str
    line: int
    message: str
    fix: str
    classic: str = ""


@dataclass
class Report:
    tool: str = TOOL
    version: str = VERSION
    files_checked: int = 0
    errors: int = 0
    warnings: int = 0
    findings: list[Finding] = field(default_factory=list)
    next_action: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "version": self.version,
            "files_checked": self.files_checked,
            "summary": {"errors": self.errors, "warnings": self.warnings},
            "findings": [asdict(f) for f in self.findings],
            "next_action": self.next_action,
        }


def _mk(gate: str, severity: str, file: str, line: int, message: str, fix: str) -> Finding:
    return Finding(gate=gate, severity=severity, file=file, line=line,
                   message=message, fix=fix, classic=GATES[gate]["classic"])


def load_config(path: str | None) -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            user = json.load(fh)
        if isinstance(user, dict):
            cfg.update(user)
    return cfg


# ---------------------------------------------------------------- Python AST gates

SECRET_NAME_RE = re.compile(r"(secret|token|passwd|password|api[_-]?key|apikey|access[_-]?key|private[_-]?key|client[_-]?secret)", re.I)
PLACEHOLDER_RE = re.compile(r"^(changeme|change_me|example|dummy|test|fake|xxx+|your[_-].*|\.\.\.|<.*>|\$\{.*\}|os\.environ.*)$", re.I)
ABS_PATH_RE = re.compile(r"^(/home/[^/]+/|/Users/[^/]+/|[A-Za-z]:\\\\Users\\\\|~/\.)", re.I)
SQL_KW_RE = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|REPLACE|CREATE|ALTER|DROP)\b", re.I)
NESTED_QUANT_RE = re.compile(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)\s*(?:[+*]|\{\d*,?\d*\})")
ALT_QUANT_RE = re.compile(r"\([^()]*\|[^()]*\)\s*[+*]")


def _python_gates(src: str, path: str, cfg: dict[str, Any]) -> list[Finding]:
    try:
        tree = ast.parse(src, filename=path)
    except SyntaxError as exc:
        return [_mk("G7_COMPLEXITY_BUDGET", "warning", path, exc.lineno or 1,
                    f"Syntax error prevents static gates: {exc.msg}",
                    "Fix the syntax error, then re-run code-rigor.")]
    findings: list[Finding] = []
    lines = src.splitlines()

    def node_line(n: ast.AST) -> int:
        return getattr(n, "lineno", 1) or 1

    # --- helpers to know whether we are inside a loop
    LOOP_TYPES = (ast.For, ast.AsyncFor, ast.While)

    # G1: loop nesting depth and membership scans inside loops
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))] + [tree]:
        # Walk only within this scope, not into nested function defs
        lookup_names = _lookup_container_names(fn)
        # Use an explicit stack to track entering/leaving loops
        work: list[tuple[ast.AST, int]] = []
        for child in getattr(fn, "body", []):
            work.append((child, 0))
        while work:
            node, depth = work.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and node is not fn:
                continue
            is_loop = isinstance(node, LOOP_TYPES)
            new_depth = depth + 1 if is_loop else depth
            if is_loop and new_depth >= cfg["loop_depth_error"]:
                findings.append(_mk(
                    "G1_NESTED_SCAN", "error", path, node_line(node),
                    f"Loop nested {new_depth} levels deep over input-sized data: worst case O(n^{new_depth}).",
                    "Replace the inner linear scan with a dict/set lookup, sort + two-pointer, prefix sums or a heap; state the worst-case complexity in a comment."))
            if is_loop:
                for sub in ast.walk(node):
                    if sub is node:
                        continue
                    if isinstance(sub, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in sub.ops):
                        right = sub.comparators[0] if sub.comparators else None
                        root_name = None
                        if isinstance(right, ast.Name):
                            root_name = right.id
                        elif isinstance(right, (ast.Attribute, ast.Subscript)):
                            base = right
                            while isinstance(base, (ast.Attribute, ast.Subscript)):
                                base = base.value
                            root_name = base.id if isinstance(base, ast.Name) else None
                        if isinstance(right, (ast.Name, ast.Attribute, ast.Subscript)) and root_name not in lookup_names and not (
                                isinstance(right, ast.Call) and getattr(right.func, "id", "") == "range"):
                            findings.append(_mk(
                                "G1_NESTED_SCAN", "warning", path, node_line(sub),
                                "Membership test (`in`) inside a loop is O(n) per iteration over a name/attribute.",
                                "Precompute a set/dict outside the loop (O(1) lookup)."))
                    if isinstance(sub, ast.AugAssign) and isinstance(sub.op, ast.Add) and isinstance(sub.target, ast.Name):
                        if _name_is_string_in_scope(fn, sub.target.id):
                            findings.append(_mk(
                                "G1_NESTED_SCAN", "warning", path, node_line(sub),
                                "String concatenation (`+=`) inside a loop builds O(n^2) intermediate strings.",
                                "Append to a list and ''.join(...) once after the loop."))
            for field_name in ("body", "orelse", "finalbody"):
                kids = getattr(node, field_name, None) or []
                for k in kids:
                    if isinstance(k, ast.AST):
                        work.append((k, new_depth))
            for h in getattr(node, "handlers", []) or []:
                for k in h.body:
                    work.append((k, new_depth))
    # de-duplicate G1 findings by (line, message)
    seen: set[tuple[int, str]] = set()
    deduped: list[Finding] = []
    for f in findings:
        key = (f.line, f.message)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(f)
    findings = deduped

    # G2: swallowed exceptions
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if node.type is None:
            findings.append(_mk("G2_ERROR_SWALLOW", "warning", path, node_line(node),
                                "Bare `except:` catches everything including KeyboardInterrupt/SystemExit.",
                                "Catch the specific exception type (e.g. `except ValueError as exc:`) and log context."))
        body = node.body
        if len(body) == 1 and isinstance(body[0], (ast.Pass, ast.Continue)):
            findings.append(_mk("G2_ERROR_SWALLOW", "error", path, node_line(node),
                                f"Exception is swallowed with `{type(body[0]).__name__.lower()}`.",
                                "Log or record the failure, re-raise, or return an explicit error value — never hide it."))

    # G3: regex with nested quantifiers or ambiguous alternation quantified
    regex_ctx_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            if NESTED_QUANT_RE.search(node.value.value) or ALT_QUANT_RE.search(node.value.value):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        regex_ctx_names.add(t.id)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value
            if NESTED_QUANT_RE.search(val) or (len(val) < 200 and ALT_QUANT_RE.search(val) and ("^" in val or "$" in val or "\\" in val)):
                findings.append(_mk("G3_REGEX_NESTED", "error", path, node_line(node),
                                    f"Regex pattern has a quantified group containing a quantifier -> catastrophic backtracking: {val[:60]!r}",
                                    "Replace with a linear parser/stack for nested delimiters, or simplify + anchor the pattern (Python 3.11+ atomic groups `(?>...)` / possessive `*+`)."))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in regex_ctx_names:
            findings.append(_mk("G3_REGEX_NESTED", "error", path, node_line(node),
                                f"Regex constant `{node.id}` has nested quantifiers (ReDoS risk).",
                                "Rewrite the pattern without nested quantifiers; prefer a parser for nested structures."))
            break

    # G4: SQL
    SQL_CALLS = {"execute", "executemany", "raw", "query", "sql"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in SQL_CALLS and node.args:
            arg = node.args[0]
            dynamic = isinstance(arg, (ast.JoinedStr, ast.BinOp, ast.Call))
            if dynamic:
                sql_text = _sql_literal_hint(arg)
                if sql_text is None or SQL_KW_RE.search(sql_text):
                    findings.append(_mk("G4_SQL_UNSAFE", "error", path, node_line(node),
                                        f"SQL is built by string interpolation in `.{node.func.attr}(...)` (injection risk).",
                                        "Pass values as parameters: `cur.execute('SELECT ... WHERE id = ?', (user_id,))`; never format SQL strings."))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            stmt = node.value
            upper = stmt.upper()
            if re.search(r"\b(UPDATE|DELETE)\b", upper) and " WHERE " not in f" {upper} " and "{" not in stmt and "%s" not in stmt:
                if len(stmt) < 500 and (" FROM " in upper or " SET " in upper):
                    findings.append(_mk("G4_SQL_UNSAFE", "error", path, node_line(node),
                                        "Destructive SQL statement has no WHERE clause (updates/ deletes every row).",
                                        "Add an explicit WHERE condition or a deliberate guard; prefer soft deletes."))
            if re.search(r"SELECT\s+\*", upper) and len(stmt) < 300 and (" FROM " in upper):
                findings.append(_mk("G4_SQL_UNSAFE", "warning", path, node_line(node),
                                    "`SELECT *` couples code to the physical schema.",
                                    "List the columns you need; schema changes should fail loudly, not silently change result shape."))

    # G5: secrets, paths, unsafe defaults
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            val = node.value
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                for t in targets:
                    if isinstance(t, ast.Name) and SECRET_NAME_RE.search(t.id):
                        if len(val.value) >= cfg["min_secret_length"] and not PLACEHOLDER_RE.match(val.value):
                            findings.append(_mk("G5_SECRET_OR_UNSAFE", "error", path, node_line(node),
                                                f"Hard-coded secret-like literal assigned to `{t.id}`.",
                                                "Read the secret from an environment variable or a vault at runtime; rotate the committed value."))
                if ABS_PATH_RE.match(val.value):
                    findings.append(_mk("G5_SECRET_OR_UNSAFE", "warning", path, node_line(node),
                                        f"Hard-coded personal absolute path: {val.value[:60]!r}.",
                                        "Resolve paths from a configured root (Path(__file__), CLI arg, env var)."))
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "verify" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                    findings.append(_mk("G5_SECRET_OR_UNSAFE", "error", path, node_line(node),
                                        "`verify=False` disables TLS certificate validation.",
                                        "Keep verification on; point the client at a proper CA bundle instead."))
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    findings.append(_mk("G5_SECRET_OR_UNSAFE", "warning", path, node_line(node),
                                        "`shell=True` invokes a shell parser on the command line.",
                                        "Pass an argument list with `shell=False` and validate inputs."))
            fname = node.func.id if isinstance(node.func, ast.Name) else None
            if fname in ("eval", "exec") and node.args and not isinstance(node.args[0], ast.Constant):
                findings.append(_mk("G5_SECRET_OR_UNSAFE", "error", path, node_line(node),
                                    f"`{fname}()` on a dynamic expression executes arbitrary code.",
                                    "Use ast.literal_eval or a schema-validated parser instead."))
            if fname == "chmod" or (isinstance(node.func, ast.Attribute) and node.func.attr == "chmod"):
                for a in node.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, int) and a.value & 0o007 == 0o007:
                        findings.append(_mk("G5_SECRET_OR_UNSAFE", "warning", path, node_line(node),
                                            "File mode grants world read/write/execute (0o...7).",
                                            "Apply least privilege: 0o600 for secrets, 0o644 for data, 0o755 for executables."))

    # G6/G7: contracts and complexity budgets
    def visit_function(fn: ast.FunctionDef | ast.AsyncFunctionDef, top_level: bool) -> None:
        args = fn.args
        n_params = len([a for a in args.args + args.posonlyargs + args.kwonlyargs if a.arg not in ("self", "cls")])
        n_params += 1 if args.vararg else 0
        n_params += 1 if args.kwarg else 0
        length = (getattr(fn, "end_lineno", fn.lineno) or fn.lineno) - fn.lineno + 1
        if length > cfg["max_function_lines"]:
            findings.append(_mk("G7_COMPLEXITY_BUDGET", "warning", path, fn.lineno,
                                f"Oversized function `{fn.name}` ({length} lines > {cfg['max_function_lines']}).",
                                "Split along information-hiding boundaries (one reason to change per function)."))
        if n_params > cfg["max_params"]:
            findings.append(_mk("G7_COMPLEXITY_BUDGET", "warning", path, fn.lineno,
                                f"Function `{fn.name}` takes {n_params} parameters (> {cfg['max_params']}).",
                                "Group related parameters into a dataclass/config object or split the function."))
        depth, max_depth = _max_control_nesting(fn)
        if max_depth > cfg["max_nesting_depth"]:
            findings.append(_mk("G7_COMPLEXITY_BUDGET", "warning", path, fn.lineno,
                                f"Function `{fn.name}` nests control flow {max_depth} levels deep (> {cfg['max_nesting_depth']}).",
                                "Invert conditions with early returns/guard clauses and extract the inner block into a helper."))
        if top_level and not fn.name.startswith("_") and len(fn.body) > 2:
            has_doc = ast.get_docstring(fn) is not None
            has_guard = any(isinstance(n, (ast.Assert, ast.Raise)) for n in ast.walk(fn))
            has_types = any(a.annotation is not None for a in args.args + args.posonlyargs + args.kwonlyargs) or fn.returns is not None
            if not has_doc and not has_guard and not has_types:
                findings.append(_mk("G6_CONTRACT_MISSING", "warning", path, fn.lineno,
                                    f"Public function `{fn.name}` has no docstring, guard (`assert`/`raise`), or type hints.",
                                    "Write the contract first: docstring with pre/postconditions + type hints, then `assert` guards or explicit `raise`."))
        for child in ast.walk(fn):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child is not fn:
                visit_function(child, top_level=False)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            visit_function(node, top_level=True)
    return findings


def _lookup_container_names(fn: ast.AST) -> set[str]:
    """Names that are visibly a set/dict (O(1) membership), from literals, calls or annotations."""
    names: set[str] = set()

    def ann_is_lookup(ann: ast.AST | None) -> bool:
        if ann is None:
            return False
        text = (ast.unparse(ann) if hasattr(ast, "unparse") else "").strip()
        if text in ("set", "frozenset", "dict", "Set", "FrozenSet", "Dict", "Mapping", "MutableMapping", "AbstractSet"):
            return True
        return any(tok in text for tok in ("set[", "frozenset[", "dict[", "Set[", "FrozenSet[", "Dict[", "Mapping[", "MutableMapping[", "AbstractSet["))

    for n in ast.walk(fn):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for a in n.args.args + n.args.posonlyargs + n.args.kwonlyargs:
                if ann_is_lookup(a.annotation):
                    names.add(a.arg)
        if isinstance(n, ast.Assign):
            val = n.value
            is_lookup = isinstance(val, (ast.Set, ast.Dict)) or (
                isinstance(val, ast.Call) and isinstance(val.func, ast.Name) and val.func.id in ("set", "dict", "frozenset", "defaultdict", "Counter"))
            if is_lookup:
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        names.add(t.id)
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and ann_is_lookup(n.annotation):
            names.add(n.target.id)
    return names



IGNORE_LINE_RE = re.compile(r"code-rigor:\s*ignore\[([A-Z0-9_,\s]+)\]")
IGNORE_FILE_RE = re.compile(r"code-rigor:\s*ignore-file\s+([A-Z0-9_,\s]+)")


def apply_suppressions(findings: list[Finding], src: str) -> list[Finding]:
    """Drop findings acknowledged inline: `# code-rigor: ignore[GATE_ID] reason` or first lines `# code-rigor: ignore-file GATE_ID`."""
    lines = src.splitlines()
    file_ignores: set[str] = set()
    for line in lines:
        m = IGNORE_FILE_RE.search(line)
        if m:
            file_ignores.update(g.strip() for g in m.group(1).split(",") if g.strip())
    line_ignores: dict[int, set[str]] = {}
    for i, line in enumerate(lines, 1):
        m = IGNORE_LINE_RE.search(line)
        if m:
            line_ignores[i] = {g.strip() for g in m.group(1).split(",") if g.strip()}
    kept: list[Finding] = []
    for f in findings:
        if f.gate in file_ignores:
            continue
        if f.gate in line_ignores.get(f.line, set()):
            continue
        kept.append(f)
    return kept


def _name_is_string_in_scope(fn: ast.AST, name: str) -> bool:
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name) and t.id == name and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                    return True
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == name:
            if isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                return True
    return False


def _sql_literal_hint(node: ast.AST) -> str | None:
    """Best-effort concatenation of literal parts, to tell SQL calls from non-SQL."""
    parts: list[str] = []
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            parts.append(n.value)
    text = " ".join(parts)
    return text if text else None


def _max_control_nesting(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[int, int]:
    max_depth = 0
    CTRL = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)

    def rec(node: ast.AST, depth: int) -> int:
        best = depth
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and child is not fn:
                continue
            d = depth + 1 if isinstance(child, CTRL) else depth
            best = max(best, rec(child, d))
        return best

    for stmt in fn.body:
        base = 1 if isinstance(stmt, CTRL) else 0
        max_depth = max(max_depth, rec(stmt, base))
    return max_depth, max_depth


# ---------------------------------------------------------------- brace-language / SQL text gates

def _brace_language_gates(src: str, path: str, cfg: dict[str, Any]) -> list[Finding]:
    """Lightweight gates for JS/TS/Go/Rust/Java/C-like files (no parser dependency)."""
    findings: list[Finding] = []
    lines = src.splitlines()
    loop_re = re.compile(r"\b(for|while)\b")
    depth = 0
    for i, line in enumerate(lines, 1):
        code = re.sub(r"//.*", "", line)
        # count loop opening before brace
        if loop_re.search(code) and "{" in code:
            depth += 1
            if depth >= cfg["loop_depth_error"]:
                findings.append(_mk("G1_NESTED_SCAN", "error", path, i,
                                    f"Loop nested {depth} levels deep (brace heuristic).",
                                    "Use a hash map/set for inner lookups or restructure the traversal; state worst-case complexity."))
        # naive closing adjustment
        if "}" in code and loop_re.search(code) is None:
            depth = max(0, depth - code.count("}"))
        elif code.count("}") > code.count("{"):
            depth = max(0, depth - (code.count("}") - code.count("{")))
    if re.search(r"catch\s*\([^)]*\)\s*\{\s*\}", src):
        line = next((i for i, l in enumerate(lines, 1) if re.search(r"catch\s*\([^)]*\)\s*\{\s*\}", l)), 1)
        findings.append(_mk("G2_ERROR_SWALLOW", "error", path, line,
                            "Empty catch block swallows an error.",
                            "Log the error and rethrow or return an explicit failure."))
    for i, line in enumerate(lines, 1):
        if re.search(r"\b(eval|exec)\s*\(", line) and not re.search(r"eval\s*\(\s*['\"]", line):
            findings.append(_mk("G5_SECRET_OR_UNSAFE", "error", path, i,
                                "Dynamic eval/exec call.",
                                "Replace with a parser or validated dispatch table."))
        if re.search(r"verify\s*:\s*false|rejectUnauthorized\s*:\s*false", line):
            findings.append(_mk("G5_SECRET_OR_UNSAFE", "error", path, i,
                                "TLS verification disabled.",
                                "Keep certificate verification enabled."))
    return findings


def _sql_file_gates(src: str, path: str, cfg: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    lines = src.splitlines()
    for i, line in enumerate(lines, 1):
        code = re.sub(r"--.*", "", line)
        upper = code.upper()
        if re.search(r"\b(DELETE\s+FROM|UPDATE)\b", upper) and " WHERE " not in f" {upper} ":
            findings.append(_mk("G4_SQL_UNSAFE", "error", path, i,
                                "Destructive SQL without WHERE clause.",
                                "Add an explicit WHERE condition; never run unscoped DELETE/UPDATE."))
        if re.search(r"SELECT\s+\*", upper):
            findings.append(_mk("G4_SQL_UNSAFE", "warning", path, i,
                                "SELECT * couples consumers to the physical schema.",
                                "Enumerate the columns needed."))
    if not re.search(r"PRIMARY\s+KEY", src, re.I) and re.search(r"CREATE\s+TABLE", src, re.I):
        line = next((i for i, l in enumerate(lines, 1) if re.search(r"CREATE\s+TABLE", l, re.I)), 1)
        findings.append(_mk("G4_SQL_UNSAFE", "warning", path, line,
                            "CREATE TABLE without a PRIMARY KEY.",
                            "Declare a primary key; every relation needs a candidate key (Codd 1970)."))
    return findings


# ---------------------------------------------------------------- orchestration

def collect_files(paths: Iterable[str], cfg: dict[str, Any]) -> list[str]:
    out: list[str] = []
    exts = tuple(cfg["extensions"])
    skip = set(cfg["skip_dirs"])
    for p in paths:
        if os.path.isfile(p):
            out.append(p)
        elif os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in skip]
                for fn in sorted(files):
                    if fn.endswith(exts):
                        out.append(os.path.join(root, fn))
        else:
            raise FileNotFoundError(p)
    return out


def analyse_file(path: str, cfg: dict[str, Any]) -> list[Finding]:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        src = fh.read()
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        findings = _python_gates(src, path, cfg)
    elif ext == ".sql":
        findings = _sql_file_gates(src, path, cfg)
    else:
        findings = _brace_language_gates(src, path, cfg)
    return apply_suppressions(findings, src)


def _next_action(findings: list[Finding]) -> str:
    if not findings:
        return "NEXT: clean — write or run the test for this slice, then commit (small, single-purpose)."
    top = sorted(findings, key=lambda f: (SEVERITY_ORDER[f.severity], f.file, f.line))[0]
    return (f"NEXT: fix {top.file}:{top.line} [{top.gate}] — {top.fix} "
            f"Then re-run: python3 gates/code_rigor.py check {top.file}")


def run_check(paths: list[str], cfg: dict[str, Any]) -> Report:
    rep = Report()
    files = collect_files(paths, cfg)
    rep.files_checked = len(files)
    for f in files:
        rep.findings.extend(analyse_file(f, cfg))
    rep.findings.sort(key=lambda x: (SEVERITY_ORDER[x.severity], x.file, x.line, x.gate))
    rep.errors = sum(1 for x in rep.findings if x.severity == "error")
    rep.warnings = sum(1 for x in rep.findings if x.severity == "warning")
    rep.next_action = _next_action(rep.findings)
    return rep


def render_text(rep: Report, limit: int) -> str:
    lines: list[str] = []
    for f in rep.findings[:limit]:
        lines.append(f"{f.file}:{f.line} {f.severity.upper()} {f.gate}: {f.message}")
        lines.append(f"    FIX: {f.fix}")
    hidden = len(rep.findings) - limit
    if hidden > 0:
        lines.append(f"... {hidden} more finding(s); run with --format json for all, or fix the top ones first.")
    lines.append(f"code-rigor v{rep.version}: {rep.errors} error(s), {rep.warnings} warning(s) in {rep.files_checked} file(s)")
    lines.append(rep.next_action)
    return "\n".join(lines)


def render_agents(rep: Report) -> str:
    by_file: dict[str, list[Finding]] = {}
    for f in rep.findings:
        by_file.setdefault(f.file, []).append(f)
    lines = ["## code-rigor findings (AGENTS.md checklist)", ""]
    if not rep.findings:
        lines.append("- [x] code-rigor: no findings")
    for path, items in by_file.items():
        lines.append(f"### {path}")
        for f in items:
            box = " " if f.severity == "error" else "x"
            lines.append(f"- [{box}] L{f.line} **{f.severity}** `{f.gate}` — {f.message} Fix: {f.fix}")
    lines.append("")
    lines.append(rep.next_action)
    return "\n".join(lines)


def selftest() -> int:
    """Tiny in-process self-check (no files written)."""
    samples = {
        "bad.py": "def f(xs, ys):\n    for x in xs:\n        for y in ys:\n            pass\n",
        "clean.py": "def f(xs):\n    return sum(xs)\n",
    }
    cfg = dict(DEFAULT_CONFIG)
    bad = _python_gates(samples["bad.py"], "bad.py", cfg)
    good = _python_gates(samples["clean.py"], "clean.py", cfg)
    assert any(f.gate == "G1_NESTED_SCAN" for f in bad), "G1 did not fire"
    assert not good, f"clean sample produced findings: {good}"
    print("code-rigor selftest: PASS (G1 fires on nested loops; clean snippet passes)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="code_rigor.py", description="Deterministic anti-vibe-coding gates (stdlib only, read-only).")
    sub = parser.add_subparsers(dest="cmd")

    p_check = sub.add_parser("check", help="run gates on files or directories")
    p_check.add_argument("paths", nargs="+")
    p_check.add_argument("--format", choices=["text", "json", "agents"], default="text")
    p_check.add_argument("--brief", action="store_true", help="show at most brief_limit findings")
    p_check.add_argument("--strict", action="store_true", help="treat warnings as failures")
    p_check.add_argument("--config", default=None, help="JSON file overriding thresholds")

    sub.add_parser("list", help="list gate catalogue")
    sub.add_parser("selftest", help="run built-in self-check")

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    if args.cmd == "list":
        for gid, meta in GATES.items():
            print(f"{gid}: {meta['title']}\n  rule: {meta['rule']}\n  classic: {meta['classic']}")
        return 0
    if args.cmd == "selftest":
        return selftest()
    if args.cmd != "check":
        parser.print_help()
        return 2

    try:
        cfg = load_config(args.config)
    except Exception as exc:  # noqa: BLE001
        print(f"code-rigor: bad config: {exc}", file=sys.stderr)
        return 2
    try:
        rep = run_check(args.paths, cfg)
    except FileNotFoundError as exc:
        print(f"code-rigor: path not found: {exc}", file=sys.stderr)
        return 2

    limit = cfg["brief_limit"] if args.brief else cfg["text_limit"]
    if args.format == "json":
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=1))
    elif args.format == "agents":
        print(render_agents(rep))
    else:
        print(render_text(rep, limit))

    failed = rep.errors > 0 or (args.strict and rep.warnings > 0)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
