#!/usr/bin/env python3
"""code_rigor.py — deterministic, zero-token anti-vibe-coding gates for coding agents.

Stdlib only (Python 3.10+). Read-only: never edits the files it inspects.

Usage
-----
    python3 gates/code_rigor.py check PATH [PATH ...] [--format text|json|agents]
                                           [--brief] [--strict] [--config FILE]
    python3 gates/code_rigor.py check-tree DIR|MANIFEST.json [...] [--manifest FILE]
                                           [--format text|json|agents] [--brief] [--strict]
                                           [--max-fanout N] [--config FILE]
    python3 gates/code_rigor.py list
    python3 gates/code_rigor.py selftest

Exit codes
----------
    0  no errors (warnings allowed unless --strict)
    1  at least one error, or a warning under --strict
    2  usage / IO error

Each finding points at a line and carries one-line `fix` and a classic CS source.
Gate catalogue: G1_NESTED_SCAN, G2_ERROR_SWALLOW, G3_REGEX_NESTED,
G4_SQL_UNSAFE, G5_SECRET_OR_UNSAFE, G6_CONTRACT_MISSING, G7_COMPLEXITY_BUDGET,
G8_TREE_ENTROPY (check-tree: directory/archive layout, NFD drift, scan-duplicate metadata;
the G8 implementation lives in gates/tree_entropy.py).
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

VERSION = "0.2.0"
TOOL = "code-rigor"

DEFAULT_CONFIG: dict[str, Any] = {
    "max_function_lines": 50,
    "max_nesting_depth": 4,
    "max_params": 6,
    "loop_depth_error": 2,
    "min_secret_length": 8,
    "brief_limit": 5,
    "text_limit": 25,
    "constant_loop_max": 64,
    "max_fanout": 15,
    "tree_title_similarity": 0.85,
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
    "G8_TREE_ENTROPY": {
        "title": "Directory/archive tree entropy (fan-out, entry point, duplicate names, NFD drift, scan duplicates)",
        "classic": "Bayer & McCreight (1972) Organization and Maintenance of Large Ordered Indexes (B-tree fan-out); Comer (1979) The Ubiquitous B-Tree; Davis & Whistler, Unicode Standard Annex #15 (NFC/NFD)",
        "rule": "Bound root fan-out (<= 15, a B-tree node), keep one canonical entry point and one archive bucket, store names in NFC, and cross-check same-page_count different-md5 files (page_count + perceptual_hash + sample_ocr_digest) before any dedup.",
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


def _with_related(f: Finding, lines: Iterable[int]) -> Finding:
    """Attach the loop-header lines of the flagged chain (not serialized; read by apply_suppressions)."""
    f.related_lines = tuple(sorted({ln for ln in lines if ln}))  # type: ignore[attr-defined]
    return f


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
    const_max = int(cfg.get("constant_loop_max", 64))
    module_ints, module_colls = _scope_constants(tree, const_max)
    module_lookups = _module_lookup_names(tree)

    # G1: unbounded loop nesting depth and membership scans inside loops.
    # A small constant iterable (literal collection, range(literal), a scope constant) or an
    # element of an enclosing loop (`for row in rows: for cell in row:`) adds at most a
    # constant factor or a linear pass, so it does not deepen the O(n^k) count.
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))] + [tree]:
        # Walk only within this scope, not into nested function defs
        fn_ints, fn_colls = _scope_constants(fn, const_max)
        shadowed = _local_binding_names(fn)
        lookup_names = _lookup_container_names(fn) | (module_lookups - shadowed)
        scope_ints = {k: v for k, v in module_ints.items() if k not in shadowed}
        scope_colls = {k: v for k, v in module_colls.items() if k not in shadowed}
        scope_ints.update(fn_ints)
        scope_colls.update(fn_colls)
        # Explicit stack: (node, unbounded loop depth, loop-header lines, element-bound names)
        work: list[tuple[ast.AST, int, tuple[int, ...], frozenset[str]]] = []
        for child in getattr(fn, "body", []):
            work.append((child, 0, (), frozenset()))
        while work:
            node, depth, chain, bound_names = work.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and node is not fn:
                continue
            is_loop = isinstance(node, LOOP_TYPES)
            if is_loop:
                bounded = _is_bounded_iterable(node, scope_ints, scope_colls, bound_names, const_max)
                new_depth = depth if bounded else depth + 1
                new_chain = chain + (node_line(node),)
                if isinstance(node, (ast.For, ast.AsyncFor)):
                    new_bound = bound_names | _target_names(node.target)
                else:
                    new_bound = bound_names
                if new_depth >= cfg["loop_depth_error"]:
                    findings.append(_with_related(_mk(
                        "G1_NESTED_SCAN", "error", path, node_line(node),
                        f"Loop nested {new_depth} levels deep over input-sized data: worst case O(n^{new_depth}).",
                        "Replace the inner linear scan with a dict/set lookup, sort + two-pointer, prefix sums or a heap; state the worst-case complexity in a comment."), new_chain))
                for sub in ast.walk(node):
                    if sub is node:
                        continue
                    if isinstance(sub, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in sub.ops):
                        right = sub.comparators[0] if sub.comparators else None
                        if isinstance(right, ast.Name):
                            root_name: str | None = right.id
                        elif isinstance(right, (ast.Attribute, ast.Subscript)):
                            base = right
                            while isinstance(base, (ast.Attribute, ast.Subscript)):
                                base = base.value
                            root_name = base.id if isinstance(base, ast.Name) else None
                        else:
                            root_name = None
                        if isinstance(right, (ast.Name, ast.Attribute, ast.Subscript)) and root_name not in lookup_names and not (
                                isinstance(right, ast.Call) and getattr(right.func, "id", "") == "range"):
                            findings.append(_with_related(_mk(
                                "G1_NESTED_SCAN", "warning", path, node_line(sub),
                                "Membership test (`in`) inside a loop is O(n) per iteration over a name/attribute.",
                                "Precompute a set/dict outside the loop (O(1) lookup)."), new_chain))
                    if isinstance(sub, ast.AugAssign) and isinstance(sub.op, ast.Add) and isinstance(sub.target, ast.Name):
                        if _name_is_string_in_scope(fn, sub.target.id):
                            findings.append(_with_related(_mk(
                                "G1_NESTED_SCAN", "warning", path, node_line(sub),
                                "String concatenation (`+=`) inside a loop builds O(n^2) intermediate strings.",
                                "Append to a list and ''.join(...) once after the loop."), new_chain))
            else:
                new_depth, new_chain, new_bound = depth, chain, bound_names
            for field_name in ("body", "orelse", "finalbody"):
                kids = getattr(node, field_name, None) or []
                for k in kids:
                    if isinstance(k, ast.AST):
                        work.append((k, new_depth, new_chain, new_bound))
            for h in getattr(node, "handlers", []) or []:
                for k in h.body:
                    work.append((k, new_depth, new_chain, new_bound))
            if isinstance(node, ast.Match):
                # A match branch is not a loop, but loops inside a case body still nest like any other branch.
                for case in node.cases:
                    for k in case.body:
                        work.append((k, new_depth, new_chain, new_bound))
    # de-duplicate G1 findings by (line, message), merging loop-chain lines for suppression
    seen_idx: dict[tuple[int, str], int] = {}
    deduped: list[Finding] = []
    for f in findings:
        key = (f.line, f.message)
        if key in seen_idx:
            prev = deduped[seen_idx[key]]
            merged = set(getattr(prev, "related_lines", ())) | set(getattr(f, "related_lines", ()))
            prev.related_lines = tuple(sorted(merged))  # type: ignore[attr-defined]
            continue
        seen_idx[key] = len(deduped)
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
            # The keyword must open a SQL statement (string start or after `;`), so prose such as
            # "cannot delete from a read-only cache" is not mistaken for unscoped SQL.
            if (re.search(r"(?:^|[;\n])\s*(?:--[^\n]*\n\s*)*(?:UPDATE|DELETE)\b", upper)
                    and not re.search(r"\bWHERE\b", upper)
                    and "{" not in stmt and "%s" not in stmt):
                if len(stmt) < 500 and re.search(r"\b(FROM|SET)\s+", upper):
                    findings.append(_mk("G4_SQL_UNSAFE", "error", path, node_line(node),
                                        "Destructive SQL statement has no WHERE clause (updates/ deletes every row).",
                                        "Add an explicit WHERE condition or a deliberate guard; prefer soft deletes."))
            if re.search(r"SELECT\s+\*", upper) and len(stmt) < 300 and re.search(r"\bFROM\s+", upper):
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
                    t_name = _assigned_name(t)
                    if t_name is not None and SECRET_NAME_RE.search(t_name):
                        if len(val.value) >= cfg["min_secret_length"] and not PLACEHOLDER_RE.match(val.value):
                            findings.append(_mk("G5_SECRET_OR_UNSAFE", "error", path, node_line(node),
                                                f"Hard-coded secret-like literal assigned to `{t_name}`.",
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
    visited_fns: set[int] = set()

    def visit_function(fn: ast.FunctionDef | ast.AsyncFunctionDef, top_level: bool) -> None:
        if id(fn) in visited_fns:
            return
        visited_fns.add(id(fn))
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


def _module_lookup_names(tree: ast.Module) -> set[str]:
    """Module-level names bound to a set/dict literal or constructor (O(1) membership inside functions)."""
    names: set[str] = set()
    for n in _iter_scope_nodes(tree):
        if isinstance(n, ast.Assign):
            val = n.value
            is_lookup = isinstance(val, (ast.Set, ast.Dict)) or (
                isinstance(val, ast.Call) and isinstance(val.func, ast.Name) and val.func.id in ("set", "dict", "frozenset", "defaultdict", "Counter"))
            if is_lookup:
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        names.add(t.id)
    return names


def _iter_scope_nodes(scope: ast.AST) -> Iterable[ast.AST]:
    """Yield nodes of one lexical scope without descending into nested functions/classes."""
    stack: list[ast.AST] = [scope]
    while stack:
        node = stack.pop()
        yield node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            stack.append(child)


def _const_int(node: ast.AST, ints: dict[str, int]) -> int | None:
    """Evaluate a literal int, a negated literal, or a name bound to one in this scope."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return int(node.value)
    if isinstance(node, ast.Name) and node.id in ints:
        return ints[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
        if isinstance(node.operand.value, int) and not isinstance(node.operand.value, bool):
            return -int(node.operand.value)
    return None


def _is_literal_element(node: ast.AST) -> bool:
    """True for a scalar literal (or nested tuple/list of them) with no runtime value."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str, bool, type(None))):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)) and isinstance(node.operand, ast.Constant):
        return isinstance(node.operand.value, (int, float))
    if isinstance(node, (ast.Tuple, ast.List)):
        return all(_is_literal_element(e) for e in node.elts)
    return False


def _const_collection_len(node: ast.AST, max_len: int) -> int | None:
    """Length of a small literal collection of constants, or None when not constant-bounded."""
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        if len(node.elts) <= max_len and all(_is_literal_element(e) for e in node.elts):
            return len(node.elts)
        return None
    if isinstance(node, ast.Dict):
        if len(node.keys) <= max_len and all(k is not None and _is_literal_element(k) for k in node.keys):
            return len(node.keys)
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)) and len(node.value) <= max_len:
        return len(node.value)
    return None


def _scope_constants(scope: ast.AST, max_len: int) -> tuple[dict[str, int], dict[str, int]]:
    """Collect names bound to literal ints or small literal collections inside one scope."""
    ints: dict[str, int] = {}
    colls: dict[str, int] = {}
    for node in _iter_scope_nodes(scope):
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        ival = _const_int(value, ints)
        clen = _const_collection_len(value, max_len)
        for t in targets:
            if not isinstance(t, ast.Name):
                continue
            if ival is not None:
                ints[t.id] = ival
            elif clen is not None:
                colls[t.id] = clen
    return ints, colls


def _is_constant_iterable(node: ast.AST, ints: dict[str, int], colls: dict[str, int], max_len: int) -> bool:
    """True when a for-iterable is bounded by a small literal constant (O(1) in input size)."""
    if _const_collection_len(node, max_len) is not None:
        return True
    if isinstance(node, ast.Name):
        return node.id in colls
    if isinstance(node, ast.Call):
        fname = node.func.id if isinstance(node.func, ast.Name) else (
            node.func.attr if isinstance(node.func, ast.Attribute) else "")
        if fname == "range" and isinstance(node.func, ast.Name):
            args = node.args
            if 1 <= len(args) <= 3 and all(_const_int(a, ints) is not None for a in args) and not node.keywords:
                lo = 0 if len(args) == 1 else _const_int(args[0], ints)
                hi = _const_int(args[0], ints) if len(args) == 1 else _const_int(args[1], ints)
                step = 1 if len(args) < 3 else _const_int(args[2], ints)
                if lo is not None and hi is not None and step is not None and step > 0:
                    span = max(0, (hi - lo + step - 1) // step)
                    return span <= max_len
            return False
        if fname in ("enumerate", "reversed", "sorted", "tuple", "list", "set", "frozenset") and len(node.args) == 1 and not node.keywords:
            return _is_constant_iterable(node.args[0], ints, colls, max_len)
        if fname in ("zip", "product", "chain") and node.args and not node.keywords:
            return all(_is_constant_iterable(a, ints, colls, max_len) for a in node.args)
    return False


def _local_binding_names(scope: ast.AST) -> set[str]:
    """Names a function scope binds itself (parameters, assignments, loop targets)."""
    if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return set()
    names = {a.arg for a in scope.args.args + scope.args.posonlyargs + scope.args.kwonlyargs}
    if scope.args.vararg:
        names.add(scope.args.vararg.arg)
    if scope.args.kwarg:
        names.add(scope.args.kwarg.arg)
    for node in _iter_scope_nodes(scope):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                names |= _target_names(t)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            names |= _target_names(node.target)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            names |= _target_names(node.target)
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            names |= _target_names(node.optional_vars)
    return names


def _target_names(target: ast.AST) -> frozenset[str]:
    """Names bound directly to elements by a for-loop target (no subscripts/attributes)."""
    if isinstance(target, ast.Name):
        return frozenset({target.id})
    if isinstance(target, (ast.Tuple, ast.List)):
        out: set[str] = set()
        for elt in target.elts:
            out |= _target_names(elt)
        return frozenset(out)
    if isinstance(target, ast.Starred):
        return _target_names(target.value)
    return frozenset()


def _is_bounded_iterable(node: ast.AST, ints: dict[str, int], colls: dict[str, int], bound_names: frozenset[str], max_len: int) -> bool:
    """A loop is bounded when its iterable is a small constant or an element of an enclosing loop."""
    if not isinstance(node, (ast.For, ast.AsyncFor)):
        return False
    if _is_constant_iterable(node.iter, ints, colls, max_len):
        return True
    return isinstance(node.iter, ast.Name) and node.iter.id in bound_names


IGNORE_LINE_RE = re.compile(r"code-rigor:\s*ignore\[([A-Z0-9_,\s]+)\]")
IGNORE_FILE_RE = re.compile(r"code-rigor:\s*ignore-file\s+([A-Z0-9_,\s]+)")


def apply_suppressions(findings: list[Finding], src: str) -> list[Finding]:
    """Drop findings acknowledged inline: `# code-rigor: ignore[GATE_ID] reason` or first lines `# code-rigor: ignore-file GATE_ID`.

    An inline ignore comment applies to the finding's own line and to every loop-header line of
    the flagged loop chain, so a comment on an outer loop also silences the finding reported on
    the inner loop line.
    """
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
        scope_lines = {f.line, *getattr(f, "related_lines", ())}
        if any(f.gate in line_ignores.get(ln, set()) for ln in scope_lines):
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


def _assigned_name(target: ast.AST) -> str | None:
    """Name a value is assigned to: `x`, `obj.attr`, or `mapping["key"]` (secret sink names)."""
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant) and isinstance(target.slice.value, str):
        return target.slice.value
    return None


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
        for field_name, value in ast.iter_fields(node):
            children = value if isinstance(value, list) else [value]
            for child in children:
                if not isinstance(child, ast.AST):
                    continue
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and child is not fn:
                    continue
                if field_name == "orelse" and isinstance(node, ast.If) and isinstance(child, ast.If):
                    # `elif` is parsed as a lone If inside the parent If's orelse: one ladder, same level.
                    best = max(best, rec(child, depth))
                    continue
                d = depth + 1 if isinstance(child, CTRL) else depth
                best = max(best, rec(child, d))
        return best

    for stmt in fn.body:
        base = 1 if isinstance(stmt, CTRL) else 0
        max_depth = max(max_depth, rec(stmt, base))
    return max_depth, max_depth


# ---------------------------------------------------------------- brace-language / SQL text gates

_SIMPLE_ELEM_RE = re.compile(r"^\s*(?:[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|0x[0-9a-fA-F]+|true|false|null|None|'[^']*'|\"[^\"]*\")\s*$")
JS_SCRIPT_EXTENSIONS = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts")
_ITER_METHOD_SUFFIX_RE = re.compile(r"(?:\.(?:iter|iter_mut|into_iter|enumerate|rev|keys|values|entries|chars|clone)\(\))+$")


def _strip_brace_noise(line: str, in_block: bool) -> tuple[str, bool]:
    """Blank out // and /* */ comments and string contents while keeping bracket columns."""
    out: list[str] = []
    i = 0
    n = len(line)
    quote: str | None = None
    while i < n:
        ch = line[i]
        if in_block:
            if ch == "*" and i + 1 < n and line[i + 1] == "/":
                in_block = False
                i += 2
            else:
                out.append(" ")
                i += 1
            continue
        if quote:
            if ch == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
                continue
            if ch == quote:
                out.append(ch)
                quote = None
            else:
                out.append(" ")
            i += 1
            continue
        if ch == "/" and i + 1 < n and line[i + 1] == "/":
            break
        if ch == "/" and i + 1 < n and line[i + 1] == "*":
            in_block = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        out.append(ch)
        i += 1
    return "".join(out), in_block


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    """Split on a separator that is outside (), [], {} nesting."""
    parts: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _match_bracket(code: str, start: int) -> str | None:
    """Return the text inside the bracket pair opening at `start` (quote noise already blanked)."""
    opener = code[start]
    closer = {"[": "]", "{": "}", "(": ")"}[opener]
    depth = 0
    for i in range(start, len(code)):
        ch = code[i]
        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return code[start + 1:i]
    return None


def _find_constant_names(src: str, max_len: int) -> tuple[dict[str, int], dict[str, int]]:
    """Collect small numeric and collection constants declared in a brace-language source."""
    cleaned: list[str] = []
    in_block = False
    for line in src.splitlines():
        code, in_block = _strip_brace_noise(line, in_block)
        cleaned.append(code)
    code = "\n".join(cleaned)
    ints: dict[str, int] = {}
    colls: dict[str, int] = {}
    num_re = re.compile(r"\b([A-Za-z_$][\w$]*)[ \t]*(?::[ \t]*[A-Za-z_$][\w$<>,\[\] \t]*?)?[ \t]*=[ \t]*(\d+)[ \t]*[;,)]?[ \t]*$", re.M)
    for m in num_re.finditer(code):
        val = int(m.group(2))
        if val <= 1000:
            ints[m.group(1)] = val
    coll_re = re.compile(r"\b([A-Za-z_$][\w$]*)[ \t]*(?::[ \t]*[^=\n]+?)?[ \t]*=[ \t]*(?:Object\.freeze\([ \t]*)?([\[{])")
    for m in coll_re.finditer(code):
        name, opener = m.group(1), m.group(2)
        if name in ("if", "for", "while", "return", "const", "let", "var", "function"):
            continue
        inner = _match_bracket(code, m.end() - 1)
        if inner is None:
            continue
        if opener == "[":
            if ";" in inner:
                parts = inner.split(";")
                if len(parts) == 2 and _SIMPLE_ELEM_RE.match(parts[0]) and parts[1].strip().isdigit() and int(parts[1].strip()) <= max_len:
                    colls[name] = int(parts[1].strip())
                continue
            elems = [e for e in _split_top_level(inner) if e.strip()]
            if elems and len(elems) <= max_len and all(_SIMPLE_ELEM_RE.match(e) for e in elems):
                colls[name] = len(elems)
        else:
            elems = [e for e in _split_top_level(inner) if e.strip()]
            if elems and len(elems) <= max_len and all(":" in e for e in elems):
                colls[name] = len(elems)
    return ints, colls


def _find_header_end(code: str, start: int) -> int:
    """Index where a loop header ends: the block-opening `{`, a statement `;`, or end of line."""
    depth = 0
    for i in range(start, len(code)):
        ch = code[i]
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif depth == 0 and ch in "{;":
            return i
    return len(code)


def _brace_iterable_constant(text: str, ints: dict[str, int], colls: dict[str, int], bound_names: frozenset[str], max_len: int) -> bool:
    """True when a for-of/for-in iterable is a small constant array/object or a linear partition element."""
    t = text.strip()
    while True:
        t2 = _ITER_METHOD_SUFFIX_RE.sub("", t).strip()
        t2 = re.sub(r"^&(?:mut[ \t]+)?", "", t2).strip()
        t2 = re.sub(r"^[*]+", "", t2).strip()
        if t2 == t:
            break
        t = t2
    if re.fullmatch(r"[A-Za-z_$][\w$]*", t):
        return t in colls or t in bound_names
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1].strip()
        if not inner:
            return True
        if ";" in inner:
            parts = inner.split(";")
            return len(parts) == 2 and bool(_SIMPLE_ELEM_RE.match(parts[0])) and parts[1].strip().isdigit() and int(parts[1].strip()) <= max_len
        elems = [e for e in _split_top_level(inner) if e.strip()]
        return len(elems) <= max_len and all(_SIMPLE_ELEM_RE.match(e) for e in elems)
    m = re.fullmatch(r"Object\.(?:keys|values|entries)\([ \t]*([A-Za-z_$][\w$]*)[ \t]*\)", t)
    if m:
        return m.group(1) in colls
    m = re.fullmatch(r"(-?\d+|[A-Za-z_$][\w$]*)[ \t]*\.\.[ \t]*=?[ \t]*(-?\d+|[A-Za-z_$][\w$]*)", t)
    if m:
        def _cv(tok: str) -> int | None:
            if re.fullmatch(r"-?\d+", tok):
                return int(tok)
            return ints.get(tok)
        lo, hi = _cv(m.group(1)), _cv(m.group(2))
        return lo is not None and hi is not None and 0 <= hi - lo <= max_len
    return False


def _brace_bindings(before: str) -> frozenset[str]:
    """Names declared by the loop variable part of a for-of/for-in header."""
    words = [w for w in re.findall(r"[A-Za-z_$][\w$]*", before)
             if w not in ("const", "let", "var", "mut", "ref", "of", "in")]
    return frozenset(words)


def _brace_header_info(word: str, rest: str, ints: dict[str, int], colls: dict[str, int],
                       bound_names: frozenset[str], max_len: int) -> tuple[bool, frozenset[str]]:
    """Classify a loop header (text after the keyword): (bounded_by_constant_or_partition, bindings)."""
    if word != "for":
        return False, frozenset()
    r = rest.strip()
    if r.startswith("(") and r.endswith(")"):
        r = r[1:-1].strip()
    if ";" in r:
        parts = [p.strip() for p in r.split(";")]
        if len(parts) != 3:
            return False, frozenset()
        bindings = _brace_bindings(parts[0].split("=")[0]) if "=" in parts[0] else frozenset()
        init = re.search(r"=\s*(\d+)", parts[0])
        cond = re.search(r"(?:<=|>=|<|>|!=|==)\s*(\d+|[A-Za-z_$][\w$]*)", parts[1])
        if not init or not cond or int(init.group(1)) > max_len:
            return False, bindings
        rhs = cond.group(1)
        limit = int(rhs) if rhs.isdigit() else ints.get(rhs)
        return (limit is not None and limit <= max_len), bindings
    sep = re.search(r"[ \t]+(?:of|in)[ \t]+", r)
    if not sep:
        return False, frozenset()
    before = r[:sep.start()]
    iterable = r[sep.end():].strip()
    bindings = _brace_bindings(before)
    return _brace_iterable_constant(iterable, ints, colls, bound_names, max_len), bindings


def _brace_language_gates(src: str, path: str, cfg: dict[str, Any]) -> list[Finding]:
    """Lightweight gates for JS/TS/Go/Rust/Java/C-like files (no parser dependency)."""
    findings: list[Finding] = []
    lines = src.splitlines()
    max_len = int(cfg.get("constant_loop_max", 64))
    is_rust = path.lower().endswith(".rs")
    loop_words = {"for", "while", "loop"} if is_rust else {"for", "while"}
    ints, colls = _find_constant_names(src, max_len)

    frames: list[dict[str, Any]] = []
    pending: dict[str, Any] | None = None
    in_block = False
    cleaned: list[str] = []
    word_re = re.compile(r"[A-Za-z_$][\w$]*")

    def active_bound() -> frozenset[str]:
        names: set[str] = set()
        for fr in frames:
            names |= fr["bindings"]
        return frozenset(names)

    for i, raw in enumerate(lines, 1):
        code, in_block = _strip_brace_noise(raw, in_block)
        cleaned.append(code)
        n = len(code)
        pos = 0
        while pos < n:
            ch = code[pos]
            if ch.isalpha() or ch in "_$":
                m = word_re.match(code, pos)
                word = m.group(0) if m else ""
                if word in loop_words and (pos == 0 or code[pos - 1] not in ".$"):
                    end = _find_header_end(code, pos + len(word))
                    rest = code[pos + len(word):end]
                    bounded, bindings = _brace_header_info(word, rest, ints, colls, active_bound(), max_len)
                    pending = {"line": i, "bounded": bounded, "bindings": bindings}
                    pos = end
                    continue
                pos += max(1, len(word))
                continue
            if ch == "{":
                is_loop = False
                bounded = False
                header_line = i
                bindings: frozenset[str] = frozenset()
                if pending is not None:
                    is_loop = True
                    bounded = bool(pending["bounded"])
                    header_line = int(pending["line"])
                    bindings = pending["bindings"]
                    pending = None
                frames.append({"is_loop": is_loop, "bounded": bounded, "line": header_line, "bindings": bindings})
                if is_loop and not bounded:
                    depth = sum(1 for fr in frames if fr["is_loop"] and not fr["bounded"])
                    if depth >= cfg["loop_depth_error"]:
                        chain = [fr["line"] for fr in frames if fr["is_loop"]] + [i]
                        findings.append(_with_related(_mk(
                            "G1_NESTED_SCAN", "error", path, header_line,
                            f"Loop nested {depth} levels deep (brace heuristic).",
                            "Use a hash map/set for inner lookups, restructure the traversal, or iterate a small constant collection; state worst-case complexity."), chain))
                pos += 1
                continue
            if ch == "}":
                if frames:
                    frames.pop()
                pos += 1
                continue
            if ch == ";":
                if pending is not None and pending["line"] == i:
                    pending = None
                pos += 1
                continue
            pos += 1
        if pending is not None and pending["line"] != i:
            pending = None

    joined = "\n".join(cleaned)
    for m in re.finditer(r"catch\s*\([^)]*\)\s*\{\s*\}", joined):
        line_no = joined.count("\n", 0, m.start()) + 1
        findings.append(_mk("G2_ERROR_SWALLOW", "error", path, line_no,
                            "Empty catch block swallows an error.",
                            "Log the error and rethrow or return an explicit failure."))
    is_js = path.lower().endswith(JS_SCRIPT_EXTENSIONS)
    for i, code in enumerate(cleaned, 1):
        literal_eval = re.search(r"eval\s*\(\s*['\"]", code)
        for m in re.finditer(r"(?<![\w$])(eval|exec)\s*\(", code):
            name = m.group(1)
            if name == "eval" and literal_eval:
                continue
            if name == "exec" and is_js and code[:m.start()].rstrip().endswith("."):
                continue  # `regex.exec(str)` is a RegExp method in JS-family files, not dynamic eval
            findings.append(_mk("G5_SECRET_OR_UNSAFE", "error", path, i,
                                "Dynamic eval/exec call.",
                                "Replace with a parser or validated dispatch table."))
            break
        if re.search(r"verify\s*:\s*false|rejectUnauthorized\s*:\s*false", code):
            findings.append(_mk("G5_SECRET_OR_UNSAFE", "error", path, i,
                                "TLS verification disabled.",
                                "Keep certificate verification enabled."))
    return findings


def _sql_statements(src: str) -> list[tuple[int, str]]:
    """Split .sql source into (first_line, statement) pairs: `--` comments dropped, statements end at `;`."""
    out: list[tuple[int, str]] = []
    buf: list[str] = []
    start: int | None = None
    for lineno, raw in enumerate(src.splitlines(), 1):
        parts = re.sub(r"--.*", "", raw).split(";")
        for idx, part in enumerate(parts):
            if part.strip():
                if start is None:
                    start = lineno
                buf.append(part)
            if idx < len(parts) - 1:  # a real `;` closed the statement
                if buf and start is not None:
                    out.append((start, "\n".join(buf)))
                buf, start = [], None
    if buf and start is not None:
        out.append((start, "\n".join(buf)))
    return out


def _sql_file_gates(src: str, path: str, cfg: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    lines = src.splitlines()
    for lineno, stmt in _sql_statements(src):
        upper = stmt.upper()
        if re.search(r"\b(DELETE\s+FROM|UPDATE)\b", upper) and not re.search(r"\bWHERE\b", upper):
            findings.append(_mk("G4_SQL_UNSAFE", "error", path, lineno,
                                "Destructive SQL without WHERE clause.",
                                "Add an explicit WHERE condition; never run unscoped DELETE/UPDATE."))
        if re.search(r"SELECT\s+\*", upper):
            findings.append(_mk("G4_SQL_UNSAFE", "warning", path, lineno,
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
    import tree_entropy

    samples = {
        "bad.py": "def f(xs, ys):\n    for x in xs:\n        for y in ys:\n            pass\n",
        "clean.py": "def f(xs):\n    return sum(xs)\n",
    }
    cfg = dict(DEFAULT_CONFIG)
    bad = _python_gates(samples["bad.py"], "bad.py", cfg)
    good = _python_gates(samples["clean.py"], "clean.py", cfg)
    assert any(f.gate == "G1_NESTED_SCAN" for f in bad), "G1 did not fire"
    assert not good, f"clean sample produced findings: {good}"
    brace = _brace_language_gates(
        "for (const a of xs) { use(a); }\nfor (const x of xs) {\n  for (const y of ys) {\n    use(x, y);\n  }\n}\n",
        "selftest.mjs", cfg)
    assert any(f.gate == "G1_NESTED_SCAN" and "2 levels deep" in f.message for f in brace), "brace single-line loop leaked depth"
    flat = [f"f{i:02d}.txt" for i in range(16)]
    messy = tree_entropy.tree_findings(tree_entropy.manifest_entries(flat), "selftest", cfg)
    assert any("fan-out" in f.message for f in messy), "G8 fan-out did not fire"
    clean = tree_entropy.tree_findings(
        tree_entropy.manifest_entries(["00_INDEX.md", "01_ACTIVE/a.pdf", "90_ARCHIVE/old.pdf"]), "selftest", cfg)
    assert not clean, f"G8 clean sample produced findings: {clean}"
    print("code-rigor selftest: PASS (G1 nested loops, G8 tree fan-out fires; clean snippets pass; brace loop balanced)")
    return 0


def _add_tree_parser(sub: Any) -> None:
    """Register the G8_TREE_ENTROPY `check-tree` subcommand on the argparse subparsers."""
    p_tree = sub.add_parser("check-tree", help="G8_TREE_ENTROPY: check a directory layout or a tree JSON manifest")
    p_tree.add_argument("paths", nargs="*", help="directory or tree manifest JSON")
    p_tree.add_argument("--manifest", action="append", default=None, help="tree JSON manifest path (repeatable)")
    p_tree.add_argument("--format", choices=["text", "json", "agents"], default="text")
    p_tree.add_argument("--brief", action="store_true", help="show at most brief_limit findings")
    p_tree.add_argument("--strict", action="store_true", help="treat warnings as failures")
    p_tree.add_argument("--max-fanout", type=int, default=None, help="override config max_fanout")
    p_tree.add_argument("--config", default=None, help="JSON file overriding thresholds")


def _emit_report(rep: Report, args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    """Print a report in the chosen format and return the process exit code (0 clean, 1 failed)."""
    limit = cfg["brief_limit"] if args.brief else cfg["text_limit"]
    if args.format == "json":
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=1))
    elif args.format == "agents":
        print(render_agents(rep))
    else:
        print(render_text(rep, limit))
    failed = rep.errors > 0 or (args.strict and rep.warnings > 0)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="code_rigor.py", description="Deterministic anti-vibe-coding gates (stdlib only, read-only).")
    sub = parser.add_subparsers(dest="cmd")

    p_check = sub.add_parser("check", help="run gates on files or directories")
    p_check.add_argument("paths", nargs="+")
    p_check.add_argument("--format", choices=["text", "json", "agents"], default="text")
    p_check.add_argument("--brief", action="store_true", help="show at most brief_limit findings")
    p_check.add_argument("--strict", action="store_true", help="treat warnings as failures")
    p_check.add_argument("--config", default=None, help="JSON file overriding thresholds")

    _add_tree_parser(sub)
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
    if args.cmd not in ("check", "check-tree"):
        parser.print_help()
        return 2

    try:
        cfg = load_config(args.config)
    except Exception as exc:  # noqa: BLE001
        print(f"code-rigor: bad config: {exc}", file=sys.stderr)
        return 2
    if args.cmd == "check-tree":
        return _run_tree_cli(args, cfg)
    try:
        rep = run_check(args.paths, cfg)
    except FileNotFoundError as exc:
        print(f"code-rigor: path not found: {exc}", file=sys.stderr)
        return 2
    return _emit_report(rep, args, cfg)


def _run_tree_cli(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    """Dispatch `check-tree`: import the G8 module lazily, run it, print the report and exit code."""
    import tree_entropy  # local import: tree_entropy imports this module for the Finding/Report contract

    if getattr(args, "max_fanout", None) is not None:
        cfg["max_fanout"] = int(args.max_fanout)
    try:
        rep = tree_entropy.run_tree_check(list(args.paths), list(args.manifest or []), cfg)
    except (FileNotFoundError, ValueError) as exc:
        print(f"code-rigor: {exc}", file=sys.stderr)
        return 2
    return _emit_report(rep, args, cfg)


if __name__ == "__main__":
    sys.exit(main())
