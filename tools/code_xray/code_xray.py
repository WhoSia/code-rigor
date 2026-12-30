#!/usr/bin/env python3
"""code_xray — deterministic static code map, dependency graph and git co-change ranker.

Stdlib only, read-only and offline.  It walks the code files of a repository,
extracts symbols (Python through the standard-library ``ast`` module; Rust and
JS/TS/MJS/CJS through clearly labelled structural regular expressions), builds
a directed dependency/reference graph, adds git churn and temporal co-change
coupling from ``git log`` and ranks files with a deterministic personalized
PageRank (power iteration).

Usage:
  python3 code_xray.py [ROOT] [--query TEXT] [--top N] [--json] [--all]
                       [--symbols] [--no-git] [--history-rev REV]
                       [--git-max-commits N]

Exit codes: 0 ok, 2 usage or IO error.
"""
# code-rigor: ignore-file G1_NESTED_SCAN — offline repo analyzer: graph, co-change and PageRank passes
# loop over (files x edges x iterations); the cost is bounded by repository size, never user input.
from __future__ import annotations

import argparse
import ast
import json
import math
import os
import posixpath
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

VERSION = "1.0.0"
SCHEMA = "code_xray/v1"

CODE_EXTENSIONS: dict[str, str] = {
    ".py": "python",
    ".rs": "rust",
    ".js": "js",
    ".mjs": "js",
    ".cjs": "js",
    ".jsx": "js",
    ".ts": "js",
    ".tsx": "js",
    ".mts": "js",
    ".cts": "js",
}

SKIP_DIRS = frozenset({
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    "dist", "build", "target", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    ".tox", ".next", ".cache", "coverage",
})

# Edge weights (one place, documented in the README).
EDGE_IMPORT = 1.0
EDGE_CALL = 0.5
EDGE_REFERENCE = 0.5
EDGE_COCHANGE = 2.0
COCHANGE_MIN_PAIR_COUNT = 2
COCHANGE_MIN_JACCARD = 0.34
COCHANGE_MAX_COMMIT_FILES = 30  # bulk/initial-graft commits are excluded from churn and co-change
MAX_FILE_BYTES = 2_000_000
ALPHA = 0.85
TOL = 1e-12
MAX_ITER = 200
DEFAULT_TOP = 20

_STOP_FUNCTION = """
a an and are as at be but by for from has have how in into is it its of on or
our so than that the their then there these this to too was were what when
where which who will with would you your
"""
_STOP_COMMIT_VERBS = """
add added adds update updated
"""
STOPWORDS = frozenset((_STOP_FUNCTION + _STOP_COMMIT_VERBS).split())

GENERIC_BASENAMES = frozenset({
    "__init__.py", "index.js", "index.ts", "index.tsx", "index.mjs", "index.cjs",
    "mod.rs", "lib.rs", "main.rs", "lib.py", "main.py", "setup.py",
})

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[가-힣]+")


# --------------------------------------------------------------------------
# Data model
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Symbol:
    """One extracted symbol definition (name, kind and 1-based line)."""

    name: str
    kind: str
    line: int


@dataclass
class ParsedSource:
    """Parsed view of one code file."""

    path: str
    lang: str
    fidelity: str
    size_bytes: int
    loc: int
    text: str
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    local_imports: dict[str, str] = field(default_factory=dict)
    calls: set[str] = field(default_factory=set)


@dataclass
class EdgeStats:
    """Counts of graph edges by origin."""

    import_edges: int = 0
    call_edges: int = 0
    reference_edges: int = 0
    cochange_edges: int = 0


@dataclass
class GitHistory:
    """Churn and temporal co-change computed from ``git log``."""

    rev: str = ""
    commits: int = 0
    churn: dict[str, int] = field(default_factory=dict)
    churn_lines: dict[str, int] = field(default_factory=dict)
    pair_counts: dict[tuple[str, str], int] = field(default_factory=dict)


@dataclass
class RankedFile:
    """One row of the ranked map."""

    rank: int
    path: str
    line: int
    score: float
    fan_in: int
    fan_out: int
    churn: int
    churn_lines: int
    loc: int
    size_bytes: int
    est_tokens: int
    fidelity: str
    symbol_count: int
    top_symbol: Symbol | None


# --------------------------------------------------------------------------
# Language parsers
# --------------------------------------------------------------------------

class _PyVisitor(ast.NodeVisitor):
    """Collects symbols, imports and calls from one Python AST."""

    def __init__(self, out: ParsedSource) -> None:
        self.out = out
        self.class_depth = 0

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Record a class and its methods."""
        self.out.symbols.append(Symbol(node.name, "class", node.lineno))
        self.class_depth += 1
        self.generic_visit(node)
        self.class_depth -= 1

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Record a function or (inside a class) a method."""
        kind = "method" if self.class_depth else "function"
        self.out.symbols.append(Symbol(node.name, kind, node.lineno))
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Record an async function or method."""
        self.visit_FunctionDef(node)  # type: ignore[arg-type]

    def visit_Import(self, node: ast.Import) -> None:
        """Record ``import x`` modules and their local aliases."""
        for alias in node.names:
            self.out.imports.append(alias.name)
            local = alias.asname or alias.name.split(".")[0]
            self.out.local_imports[local] = alias.name if alias.asname else alias.name.split(".")[0]

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        """Record ``from x import y`` modules and imported names."""
        prefix = "." * (node.level or 0) + (node.module or "")
        self.out.imports.append(prefix or ".")
        for alias in node.names:
            if alias.name == "*":
                continue
            local = alias.asname or alias.name
            if prefix in ("", ".") or prefix.endswith("."):
                self.out.local_imports[local] = (prefix or ".") + alias.name
            else:
                self.out.local_imports[local] = prefix

    def visit_Call(self, node: ast.Call) -> None:
        """Record simple and ``mod.func`` call targets."""
        func = node.func
        if isinstance(func, ast.Name):
            self.out.calls.add(func.id)
        elif isinstance(func, ast.Attribute):
            parts = _attr_chain(func)
            self.out.calls.add(parts[-1])
            if len(parts) >= 2:
                self.out.calls.add(".".join(parts[-2:]))
        self.generic_visit(node)


def _attr_chain(node: ast.Attribute) -> list[str]:
    """Return a dotted attribute chain such as ``a.b.c`` as a list."""
    parts: list[str] = []
    cur: ast.AST = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    parts.reverse()
    return parts


def parse_python(path: str, text: str, size_bytes: int, loc: int) -> ParsedSource:
    """Parse Python source with ``ast`` (fidelity ``AST`` or ``AST-error``)."""
    out = ParsedSource(path=path, lang="python", fidelity="AST", size_bytes=size_bytes, loc=loc, text=text)
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        out.fidelity = "AST-error"
        return out
    _PyVisitor(out).visit(tree)
    return out


_RUST_FN = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:default\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?"
    r'(?:extern\s+"[^"]*"\s+)?fn\s+([A-Za-z_]\w*)'
)
_RUST_STRUCT = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?struct\s+([A-Za-z_]\w*)")
_RUST_ENUM = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?enum\s+([A-Za-z_]\w*)")
_RUST_TRAIT = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:unsafe\s+)?trait\s+([A-Za-z_]\w*)")
_RUST_IMPL = re.compile(r"^\s*(?:unsafe\s+)?impl(?:\s*<[^>]*>)?\s+(?:[^\{]*?\bfor\s+)?([A-Za-z_]\w*)")
_RUST_USE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);")
_RUST_MOD = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+([A-Za-z_]\w*)\s*;")
_RUST_CALL = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_]\w*)\s*\(")
_RUST_PATH_CALL = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_]\w*)::([A-Za-z_]\w*)\s*\(")
_RUST_KEYWORDS = frozenset({
    "fn", "if", "for", "while", "match", "loop", "return", "let", "mut", "pub", "impl",
    "struct", "enum", "trait", "use", "mod", "where", "as", "in", "ref", "move", "unsafe",
    "async", "await", "const", "static", "type", "crate", "self", "super", "Some", "None",
    "Ok", "Err", "assert", "assert_eq", "vec", "println", "format", "write", "panic",
})


def _rust_use_targets(spec: str) -> Iterator[tuple[str, str]]:
    """Yield ``(local_name, module_path)`` pairs from one Rust ``use`` path."""
    spec = spec.strip()
    brace = re.search(r"^(.*)::\{([^}]*)\}$", spec)
    if brace:
        module = brace.group(1)
        for item in brace.group(2).split(","):
            item = item.strip()
            if not item:
                continue
            original, _, alias = item.partition(" as ")
            local = (alias or original).strip()
            if original.strip() == "self":
                yield module.rsplit("::", 1)[-1], module.rsplit("::", 1)[0] if "::" in module else module
            else:
                yield local, module
        return
    parts = spec.split("::")
    if len(parts) < 2:
        return
    module = "::".join(parts[:-1])
    original, _, alias = parts[-1].partition(" as ")
    yield (alias or original).strip(), module


def parse_rust(path: str, text: str, size_bytes: int, loc: int) -> ParsedSource:
    """Parse Rust source with structural regular expressions (fidelity ``structural-regex``)."""
    out = ParsedSource(path=path, lang="rust", fidelity="structural-regex", size_bytes=size_bytes, loc=loc, text=text)
    lines = text.splitlines()
    depth = 0
    impl_stack: list[int] = []
    for lineno, line in enumerate(lines, 1):
        while impl_stack and depth <= impl_stack[-1]:
            impl_stack.pop()
        m = _RUST_FN.match(line)
        if m:
            out.symbols.append(Symbol(m.group(1), "method" if impl_stack else "function", lineno))
        elif (m := _RUST_STRUCT.match(line)) is not None:
            out.symbols.append(Symbol(m.group(1), "struct", lineno))
        elif (m := _RUST_ENUM.match(line)) is not None:
            out.symbols.append(Symbol(m.group(1), "enum", lineno))
        elif (m := _RUST_TRAIT.match(line)) is not None:
            out.symbols.append(Symbol(m.group(1), "trait", lineno))
        elif (m := _RUST_IMPL.match(line)) is not None:
            out.symbols.append(Symbol(m.group(1), "impl", lineno))
            if "{" in line:
                impl_stack.append(depth)
        elif (m := _RUST_USE.match(line)) is not None:
            spec = m.group(1)
            if not spec.strip().startswith(("std::", "core::", "alloc::")):
                for local, module in _rust_use_targets(spec):
                    module = module.removeprefix("crate::")
                    if module and module not in ("crate",):
                        out.imports.append(module)
                        out.local_imports[local] = module
        elif (m := _RUST_MOD.match(line)) is not None:
            out.imports.append(m.group(1))
            out.local_imports[m.group(1)] = m.group(1)
        depth += line.count("{") - line.count("}")
    for m in _RUST_PATH_CALL.finditer(text):
        out.calls.add(f"{m.group(1)}::{m.group(2)}")
        out.calls.add(m.group(2))
    for m in _RUST_CALL.finditer(text):
        name = m.group(1)
        if name not in _RUST_KEYWORDS:
            out.calls.add(name)
    return out


_JS_FUNC = re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)")
_JS_CLASS = re.compile(r"^\s*(?:export\s+(?:default\s+)?)?class\s+([A-Za-z_$][\w$]*)")
_JS_ARROW = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
)
_JS_FN_EXPR = re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?function\b")
_JS_METHOD = re.compile(r"^\s{2,}(?:static\s+)?(?:async\s+)?([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{")
_JS_REQUIRE = re.compile(r"""require\s*\(\s*['"]([^'"]+)['"]\s*\)""")
_JS_IMPORT_FROM = re.compile(r"""(?:import|export)\s+[^;'"]*?\bfrom\s*['"]([^'"]+)['"]""")
_JS_IMPORT_BARE = re.compile(r"""^\s*import\s+['"]([^'"]+)['"]""")
_JS_REQUIRE_ASSIGN = re.compile(
    r"""(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*require\s*\(\s*['"]([^'"]+)['"]\s*\)"""
)
_JS_DESTRUCT_REQUIRE = re.compile(
    r"""(?:const|let|var)\s*\{([^}]*)\}\s*=\s*require\s*\(\s*['"]([^'"]+)['"]\s*\)"""
)
_JS_IMPORT_NAMED = re.compile(r"""import\s*\{([^}]*)\}\s*from\s*['"]([^'"]+)['"]""")
_JS_IMPORT_DEFAULT = re.compile(r"""import\s+([A-Za-z_$][\w$]*)\s*(?:,\s*\{[^}]*\})?\s*from\s*['"]([^'"]+)['"]""")
_JS_CALL = re.compile(r"(?<![A-Za-z0-9_$.])([A-Za-z_$][\w$]*)\s*\(")
_JS_ATTR_CALL = re.compile(r"(?<![A-Za-z0-9_$])([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)\s*\(")
_JS_KEYWORDS = frozenset({
    "if", "for", "while", "switch", "catch", "function", "return", "typeof", "require",
    "new", "delete", "void", "await", "async", "yield", "throw", "import", "export", "super",
})


def _split_names(blob: str) -> Iterator[str]:
    """Yield local names from a JS named-import list like ``a, b as c``."""
    for item in blob.split(","):
        item = item.strip()
        if not item:
            continue
        _, _, alias = item.partition(":")
        local = (alias or item).strip()
        if re.fullmatch(r"[A-Za-z_$][\w$]*", local):
            yield local


def parse_js(path: str, text: str, size_bytes: int, loc: int) -> ParsedSource:
    """Parse JS/TS/MJS/CJS source with structural regular expressions."""
    out = ParsedSource(path=path, lang="js", fidelity="structural-regex", size_bytes=size_bytes, loc=loc, text=text)
    for lineno, line in enumerate(text.splitlines(), 1):
        m = _JS_FUNC.match(line) or _JS_CLASS.match(line) or _JS_ARROW.match(line) or _JS_FN_EXPR.match(line)
        if m:
            kind = "class" if _JS_CLASS.match(line) else ("class" if "class " in line else "function")
            out.symbols.append(Symbol(m.group(1), kind, lineno))
        elif (mm := _JS_METHOD.match(line)) is not None and mm.group(1) not in _JS_KEYWORDS:
            out.symbols.append(Symbol(mm.group(1), "method", lineno))
    for m in _JS_REQUIRE.finditer(text):
        out.imports.append(m.group(1))
    for m in _JS_IMPORT_FROM.finditer(text):
        out.imports.append(m.group(1))
    for m in _JS_IMPORT_BARE.finditer(text):
        out.imports.append(m.group(1))
    for m in _JS_REQUIRE_ASSIGN.finditer(text):
        out.local_imports[m.group(1)] = m.group(2)
    for m in _JS_DESTRUCT_REQUIRE.finditer(text):
        for local in _split_names(m.group(1)):
            out.local_imports[local] = m.group(2)
    for m in _JS_IMPORT_NAMED.finditer(text):
        for local in _split_names(m.group(1)):
            out.local_imports[local] = m.group(2)
    for m in _JS_IMPORT_DEFAULT.finditer(text):
        out.local_imports[m.group(1)] = m.group(2)
    for m in _JS_ATTR_CALL.finditer(text):
        out.calls.add(m.group(2))
        out.calls.add(f"{m.group(1)}.{m.group(2)}")
    for m in _JS_CALL.finditer(text):
        if m.group(1) not in _JS_KEYWORDS:
            out.calls.add(m.group(1))
    return out


def parse_source(path: str, lang: str, text: str) -> ParsedSource:
    """Dispatch to the parser for ``lang`` and mark parser fidelity."""
    size_bytes = len(text.encode("utf-8", errors="replace"))
    loc = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    if lang == "python":
        return parse_python(path, text, size_bytes, loc)
    if lang == "rust":
        return parse_rust(path, text, size_bytes, loc)
    return parse_js(path, text, size_bytes, loc)


# --------------------------------------------------------------------------
# Repository walk and module resolution
# --------------------------------------------------------------------------

def discover_code_files(root: Path) -> list[str]:
    """Return sorted repo-relative POSIX paths of code files under ``root``."""
    if not root.is_dir():
        raise FileNotFoundError(f"root is not a directory: {root}")
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(filenames):
            if os.path.splitext(fn)[1].lower() not in CODE_EXTENSIONS:
                continue
            full = Path(dirpath) / fn
            try:
                too_big = full.stat().st_size > MAX_FILE_BYTES
            except OSError:
                too_big = True
            if too_big:
                continue
            found.append(full.relative_to(root).as_posix())
    return sorted(found)


def _python_suffix_map(paths: Iterable[str]) -> dict[str, list[str]]:
    """Map dotted Python module suffixes to file paths (``pkg.mod`` -> ``pkg/mod.py``)."""
    suffixes: dict[str, list[str]] = {}
    for p in paths:
        if not p.endswith(".py"):
            continue
        stem = p[:-3].replace("/", ".")
        if stem.endswith(".__init__"):
            stem = stem[: -len(".__init__")]
        parts = stem.split(".")
        for start in range(len(parts)):
            key = ".".join(parts[start:])
            suffixes.setdefault(key, []).append(p)
    return suffixes


def _resolve_python(module: str, src_path: str, path_set: set[str], suffix_map: dict[str, list[str]]) -> str | None:
    """Resolve a Python module spec to a repo file, or None."""
    if not module:
        return None
    dots = len(module) - len(module.lstrip("."))
    rest = module.lstrip(".")
    if dots:
        base = posixpath.dirname(src_path)
        for _ in range(dots - 1):
            base = posixpath.dirname(base)
        rel = ((base + "/") if base else "") + rest.replace(".", "/")
        rel = rel.rstrip("/")
    else:
        rel = rest.replace(".", "/")
    if not rel:
        return None
    for cand in (rel + ".py", rel + "/__init__.py"):
        if cand in path_set:
            return cand
    matches = sorted(suffix_map.get(rel, []))
    return matches[0] if len(matches) == 1 else None


def _resolve_js(spec: str, src_path: str, path_set: set[str]) -> str | None:
    """Resolve a relative JS/TS import spec to a repo file, or None."""
    if not spec.startswith("."):
        return None
    base = posixpath.normpath(posixpath.join(posixpath.dirname(src_path), spec))
    candidates = [base, base + ".js", base + ".mjs", base + ".cjs", base + ".ts", base + ".tsx",
                  base + ".jsx", base + "/index.js", base + "/index.mjs", base + "/index.ts"]
    for cand in candidates:
        if cand in path_set:
            return cand
    return None


def _rust_suffix_map(paths: Iterable[str]) -> dict[str, list[str]]:
    """Map Rust module suffixes (``costs`` -> ``src/costs.rs`` or ``src/costs/mod.rs``)."""
    suffixes: dict[str, list[str]] = {}
    for p in paths:
        if not p.endswith(".rs"):
            continue
        stem = p[:-3]
        if stem.endswith("/mod"):
            stem = stem[: -len("/mod")]
        parts = stem.split("/")
        for start in range(len(parts)):
            key = "/".join(parts[start:])
            suffixes.setdefault(key, []).append(p)
    return suffixes


def _resolve_rust(module: str, src_path: str, path_set: set[str], suffix_map: dict[str, list[str]]) -> str | None:
    """Resolve a Rust module path to a repo file, or None."""
    rel = module.replace("::", "/").strip("/")
    if not rel:
        return None
    if rel.startswith(("self/", "super/")):
        base = posixpath.dirname(src_path)
        parts = rel.split("/")
        while parts and parts[0] in ("self", "super"):
            if parts.pop(0) == "super":
                base = posixpath.dirname(base)
        rel = ((base + "/") if base else "") + "/".join(parts)
    for cand in (posixpath.normpath(rel + ".rs"), posixpath.normpath("src/" + rel + ".rs"),
                 posixpath.normpath(rel + "/mod.rs"), posixpath.normpath("src/" + rel + "/mod.rs")):
        if cand in path_set:
            return cand
    matches = sorted(suffix_map.get(rel, []))
    return matches[0] if len(matches) == 1 else None


# --------------------------------------------------------------------------
# git history: churn + temporal co-change coupling
# --------------------------------------------------------------------------

def _git(root: Path, args: list[str]) -> str:
    """Run one read-only git command in ``root`` and return stdout."""
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def collect_git_history(root: Path, code_paths: set[str], history_rev: str | None = None,
                        max_commits: int = 300) -> GitHistory:
    """Collect per-file churn and co-change pair counts from git log up to ``history_rev``."""
    rev = history_rev or "HEAD"
    try:
        out = _git(root, ["log", "--no-merges", "--no-renames", "--numstat", f"--max-count={max_commits}",
                          "--format=@@@%H|%ct", rev])
        resolved = _git(root, ["rev-parse", "--short=12", rev]).strip()
    except (RuntimeError, FileNotFoundError):
        return GitHistory()
    churn: dict[str, int] = {}
    churn_lines: dict[str, int] = {}
    pair_counts: dict[tuple[str, str], int] = {}
    commits = 0
    for chunk in out.split("@@@")[1:]:
        lines = chunk.splitlines()
        if not lines:
            continue
        touched: set[str] = set()
        for line in lines[1:]:
            parts = line.split("\t")
            if len(parts) != 3:
                continue
            added, deleted, path = parts
            if path not in code_paths:
                continue
            touched.add(path)
            add_n = int(added) if added.isdigit() else 0
            del_n = int(deleted) if deleted.isdigit() else 0
            churn_lines[path] = churn_lines.get(path, 0) + add_n + del_n
        if not touched or len(touched) > COCHANGE_MAX_COMMIT_FILES:
            continue
        commits += 1
        ordered = sorted(touched)
        for path in ordered:
            churn[path] = churn.get(path, 0) + 1
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                pair_counts[(a, b)] = pair_counts.get((a, b), 0) + 1
    return GitHistory(rev=resolved, commits=commits, churn=churn, churn_lines=churn_lines, pair_counts=pair_counts)


def cochange_edges(history: GitHistory) -> dict[tuple[str, str], float]:
    """Return Jaccard-weighted co-change coupling for pairs that clear the threshold."""
    edges: dict[tuple[str, str], float] = {}
    for (a, b), pair in history.pair_counts.items():
        union = history.churn.get(a, 0) + history.churn.get(b, 0) - pair
        if union <= 0:
            continue
        jaccard = pair / union
        if pair >= COCHANGE_MIN_PAIR_COUNT or jaccard >= COCHANGE_MIN_JACCARD:
            edges[(a, b)] = round(jaccard, 6)
    return edges


# --------------------------------------------------------------------------
# Graph build and PageRank
# --------------------------------------------------------------------------

def _add_weight(weights: dict[str, dict[str, float]], src: str, dst: str, w: float) -> None:
    """Add ``w`` to the directed edge ``src -> dst`` when ``src != dst``."""
    if src == dst:
        return
    row = weights.setdefault(src, {})
    row[dst] = row.get(dst, 0.0) + w


def _resolve(f: ParsedSource, spec: str, paths: set[str], py_suffix: dict[str, list[str]],
             rs_suffix: dict[str, list[str]]) -> str | None:
    """Resolve one module spec against the language-appropriate resolver."""
    if f.lang == "python":
        return _resolve_python(spec, f.path, paths, py_suffix)
    if f.lang == "rust":
        return _resolve_rust(spec, f.path, paths, rs_suffix)
    return _resolve_js(spec, f.path, paths)


def build_graph(files: list[ParsedSource], history: GitHistory | None = None) -> tuple[dict[str, dict[str, float]], EdgeStats]:
    """Build the directed weighted dependency/reference graph across parsed code files."""
    paths = {f.path for f in files}
    py_suffix = _python_suffix_map(paths)
    rs_suffix = _rust_suffix_map(paths)
    weights: dict[str, dict[str, float]] = {f.path: {} for f in files}
    stats = EdgeStats()

    for f in files:
        resolved_local: dict[str, str] = {}
        for local, spec in f.local_imports.items():
            target = _resolve(f, spec, paths, py_suffix, rs_suffix)
            if target:
                resolved_local[local] = target
        for spec in f.imports:
            target = _resolve(f, spec, paths, py_suffix, rs_suffix)
            if target and target != f.path:
                _add_weight(weights, f.path, target, EDGE_IMPORT)
                stats.import_edges += 1
        for call in f.calls:
            target = None
            if "." in call:
                prefix, _attr = call.split(".", 1)
                target = resolved_local.get(prefix)
                if target is None and prefix in f.local_imports:
                    target = _resolve(f, f.local_imports[prefix], paths, py_suffix, rs_suffix)
            elif call in resolved_local:
                target = resolved_local[call]
            if target and target != f.path:
                _add_weight(weights, f.path, target, EDGE_CALL)
                stats.call_edges += 1

    _add_reference_edges(files, weights, stats)

    for (a, b), jaccard in sorted(cochange_edges(history).items() if history else []):
        if a in weights and b in weights:
            _add_weight(weights, a, b, EDGE_COCHANGE * jaccard)
            _add_weight(weights, b, a, EDGE_COCHANGE * jaccard)
            stats.cochange_edges += 1
    return weights, stats


def _add_reference_edges(files: list[ParsedSource], weights: dict[str, dict[str, float]], stats: EdgeStats) -> None:
    """Add low-weight edges when a file's text mentions another code file's basename."""
    by_name: dict[str, list[str]] = {}
    for f in files:
        base = posixpath.basename(f.path)
        if base in GENERIC_BASENAMES or len(base) < 6:
            continue
        by_name.setdefault(base, []).append(f.path)
    if not by_name:
        return
    pattern = re.compile("|".join(re.escape(n) for n in sorted(by_name, key=len, reverse=True)))
    for f in files:
        seen: set[str] = set()
        for m in pattern.finditer(f.text):
            for target in by_name[m.group(0)]:
                if target != f.path and target not in seen:
                    seen.add(target)
                    _add_weight(weights, f.path, target, EDGE_REFERENCE)
                    stats.reference_edges += 1


def pagerank(weights: dict[str, dict[str, float]], personalization: list[float] | None = None,
             alpha: float = ALPHA, tol: float = TOL, max_iter: int = MAX_ITER) -> list[float]:
    """Deterministic personalized PageRank by power iteration (dangling mass returns to s)."""
    nodes = sorted(weights)
    n = len(nodes)
    if n == 0:
        return []
    index = {p: i for i, p in enumerate(nodes)}
    if personalization is None:
        s = [1.0 / n] * n
    else:
        total = sum(personalization)
        s = [x / total for x in personalization] if total > 0 else [1.0 / n] * n
    outs: list[list[tuple[int, float]]] = []
    out_sum = [0.0] * n
    for p in nodes:
        row = [(index[dst], w) for dst, w in sorted(weights[p].items()) if dst in index and w > 0]
        outs.append(row)
        out_sum[index[p]] = sum(w for _, w in row)
    rank = list(s)
    for _ in range(max_iter):
        new = [(1.0 - alpha) * s[i] for i in range(n)]
        dangling = 0.0
        for i in range(n):
            if out_sum[i] <= 0:
                dangling += rank[i]
                continue
            share = alpha * rank[i] / out_sum[i]
            for j, w in outs[i]:
                new[j] += share * w
        if dangling:
            for j in range(n):
                new[j] += alpha * dangling * s[j]
        delta = sum(abs(new[i] - rank[i]) for i in range(n))
        rank = new
        if delta < tol:
            break
    return rank


# --------------------------------------------------------------------------
# Query matching and ranking
# --------------------------------------------------------------------------

def query_terms(query: str) -> list[str]:
    """Tokenize a query into unique lowercase terms (stopwords and <3 chars dropped)."""
    terms: list[str] = []
    for tok in _TOKEN_RE.findall((query or "").lower()):
        candidates = [tok]
        if "_" in tok:
            candidates.extend(p for p in tok.split("_") if len(p) >= 3)
        for cand in candidates:
            if len(cand) < 3 or cand in STOPWORDS or cand in terms:
                continue
            terms.append(cand)
    return terms


def keyword_scores(files: list[ParsedSource], terms: list[str]) -> list[tuple[int, int]]:
    """Return ``(distinct_terms_matched, occurrences)`` for every file (the simple grep baseline)."""
    scores: list[tuple[int, int]] = []
    for f in files:
        low = f.text.lower()
        matched = 0
        occurrences = 0
        for term in terms:
            count = low.count(term)
            if count:
                matched += 1
                occurrences += count
        scores.append((matched, occurrences))
    return scores


def idf_weighted_seeds(lowers: list[str], terms: list[str]) -> list[float]:
    """IDF-weighted lexical seed vector: sum over matched terms of idf * (1 + ln(1 + tf))."""
    n = len(lowers)
    if not terms or n == 0:
        return [0.0] * n
    df = {t: sum(1 for low in lowers if t in low) for t in terms}
    idf = {t: math.log((n + 1) / (df[t] + 1)) + 1.0 for t in terms}
    seeds: list[float] = []
    for low in lowers:
        total = 0.0
        for t in terms:
            count = low.count(t)
            if count:
                total += idf[t] * (1.0 + math.log(1 + count))
        seeds.append(total)
    return seeds


@dataclass
class RepoIndex:
    """Indexed repository: parsed files, graph, git history and rankings."""

    root: str
    files: list[ParsedSource]
    history: GitHistory
    weights: dict[str, dict[str, float]]
    stats: EdgeStats
    fan_in: dict[str, int]
    fan_out: dict[str, int]
    index_ms: float = 0.0
    _by_path: dict[str, ParsedSource] = field(default_factory=dict, repr=False)
    _lower: list[str] = field(default_factory=list, repr=False)

    @classmethod
    def build(cls, root: str | Path, history_rev: str | None = None, use_git: bool = True,
              max_history: int = 300) -> "RepoIndex":
        """Walk ``root``, parse code files, build the graph and collect git history."""
        t0 = time.perf_counter()
        root_path = Path(root).resolve()
        rel_paths = discover_code_files(root_path)
        files: list[ParsedSource] = []
        for rel in rel_paths:
            text = (root_path / rel).read_text(encoding="utf-8", errors="replace")
            lang = CODE_EXTENSIONS[Path(rel).suffix.lower()]
            files.append(parse_source(rel, lang, text))
        history = GitHistory()
        if use_git:
            try:
                history = collect_git_history(root_path, {f.path for f in files}, history_rev, max_history)
            except RuntimeError:
                history = GitHistory()
        weights, stats = build_graph(files, history)
        fan_in = {f.path: 0 for f in files}
        fan_out = {f.path: sum(1 for dst in weights.get(f.path, {}) if dst != f.path) for f in files}
        for src, row in weights.items():
            for dst in row:
                if dst != src and dst in fan_in:
                    fan_in[dst] += 1
        idx = cls(root=str(root_path), files=files, history=history, weights=weights, stats=stats,
                  fan_in=fan_in, fan_out=fan_out, index_ms=(time.perf_counter() - t0) * 1000.0)
        idx._by_path = {f.path: f for f in files}
        idx._lower = [f.text.lower() for f in files]
        return idx

    def seed_scores(self, query: str) -> list[float]:
        """Raw IDF-weighted query seed vector aligned with ``self.files`` (zeros without terms)."""
        return idf_weighted_seeds(self._lower, query_terms(query))

    def personalization_from_query(self, query: str) -> list[float] | None:
        """IDF-weighted query seed vector; None means uniform personalization (global PageRank)."""
        vec = self.seed_scores(query)
        return vec if sum(vec) > 0 else None

    def rank(self, query: str | None = None, top: int | None = None) -> list[RankedFile]:
        """Rank files by personalized PageRank (uniform when no query terms match)."""
        s = self.personalization_from_query(query) if query else None
        scores = pagerank(self.weights, s)
        sorted_paths = sorted(self.weights)
        order = sorted(range(len(sorted_paths)),
                       key=lambda i: (-round(scores[i], 12), -self.history.churn.get(sorted_paths[i], 0),
                                      sorted_paths[i]))
        ranked: list[RankedFile] = []
        for pos, i in enumerate(order, 1):
            if top is not None and pos > top:
                break
            path = sorted_paths[i]
            f = self._by_path[path]
            top_sym = min(f.symbols, key=lambda s2: (s2.line, s2.name)) if f.symbols else None
            ranked.append(RankedFile(
                rank=pos, path=path, line=top_sym.line if top_sym else 1, score=scores[i],
                fan_in=self.fan_in.get(path, 0), fan_out=self.fan_out.get(path, 0),
                churn=self.history.churn.get(path, 0), churn_lines=self.history.churn_lines.get(path, 0),
                loc=f.loc, size_bytes=f.size_bytes, est_tokens=f.size_bytes // 4,
                fidelity=f.fidelity, symbol_count=len(f.symbols), top_symbol=top_sym,
            ))
        return ranked

    def summary(self) -> dict[str, Any]:
        """Totals, fidelity split and graph counts for the JSON header."""
        by_lang: dict[str, int] = {}
        by_fidelity: dict[str, int] = {}
        for f in self.files:
            by_lang[f.lang] = by_lang.get(f.lang, 0) + 1
            by_fidelity[f.fidelity] = by_fidelity.get(f.fidelity, 0) + 1
        total_bytes = sum(f.size_bytes for f in self.files)
        return {
            "files": len(self.files),
            "bytes": total_bytes,
            "lines": sum(f.loc for f in self.files),
            "est_tokens": total_bytes // 4,
            "symbols": sum(len(f.symbols) for f in self.files),
            "languages": dict(sorted(by_lang.items())),
            "fidelity": dict(sorted(by_fidelity.items())),
            "history_rev": self.history.rev,
            "history_commits": self.history.commits,
            "graph": {
                "import_edges": self.stats.import_edges,
                "call_edges": self.stats.call_edges,
                "reference_edges": self.stats.reference_edges,
                "cochange_edges": self.stats.cochange_edges,
            },
            "index_ms": round(self.index_ms, 1),
        }

    def to_dict(self, query: str | None = None, top: int = DEFAULT_TOP, include_symbols: bool = False) -> dict[str, Any]:
        """Compact JSON document for the ranked map."""
        rows = self.rank(query, top)
        out: dict[str, Any] = {
            "schema": SCHEMA,
            "version": VERSION,
            "root": self.root,
            "query": query or "",
            "terms": query_terms(query or ""),
            "summary": self.summary(),
            "ranked": [
                {
                    "rank": r.rank, "file": r.path, "line": r.line, "score": round(r.score, 6),
                    "fan_in": r.fan_in, "fan_out": r.fan_out, "churn": r.churn, "churn_lines": r.churn_lines,
                    "bytes": r.size_bytes, "loc": r.loc, "est_tokens": r.est_tokens,
                    "fidelity": r.fidelity, "symbols": r.symbol_count,
                    "top_symbol": (f"{r.top_symbol.name}:{r.top_symbol.kind}@{r.top_symbol.line}"
                                   if r.top_symbol else ""),
                }
                for r in rows
            ],
        }
        if include_symbols:
            out["symbol_lists"] = {
                r.path: [[s.name, s.kind, s.line] for s in self._by_path[r.path].symbols]
                for r in rows
            }
        return out

    def format_table(self, query: str | None = None, top: int = DEFAULT_TOP) -> str:
        """One-screen human-readable ranked map (file:line, rank, fan_in, fan_out, churn, est_tokens)."""
        s = self.summary()
        rows = self.rank(query, top)
        head = (
            f"code_xray v{VERSION}  files={s['files']}  bytes={s['bytes']:,}  est_tokens={s['est_tokens']:,}  "
            f"symbols={s['symbols']}  history={s['history_rev'] or '-'}({s['history_commits']} commits)  "
            f"edges: import={s['graph']['import_edges']} call={s['graph']['call_edges']} "
            f"ref={s['graph']['reference_edges']} cochange={s['graph']['cochange_edges']}"
        )
        lines = [head]
        if query:
            terms = query_terms(query)
            lines.append(f"query: {query!r}  terms={','.join(terms) if terms else '-'}")
        lines.append(f"{'#':>3}  {'file:line':<48} {'score':>8} {'fan_in':>6} {'fan_out':>7} {'churn':>5} {'est_tok':>8}  fidelity")
        for r in rows:
            loc = f"{r.path}:{r.line}"
            if len(loc) > 48:
                loc = "…" + loc[-47:]
            lines.append(
                f"{r.rank:>3}  {loc:<48} {r.score:>8.4f} {r.fan_in:>6} {r.fan_out:>7} {r.churn:>5} "
                f"{r.est_tokens:>8}  {r.fidelity}"
            )
        return "\n".join(lines)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    """CLI argument parser."""
    p = argparse.ArgumentParser(prog="code_xray.py", description="Deterministic code map + co-change ranker")
    p.add_argument("root", nargs="?", default=".", help="repository root (default: .)")
    p.add_argument("--query", default="", help="query text; keywords seed personalized PageRank")
    p.add_argument("--top", type=int, default=DEFAULT_TOP, help="number of ranked files to show")
    p.add_argument("--all", action="store_true", help="show every indexed file")
    p.add_argument("--json", action="store_true", help="print compact JSON instead of the table")
    p.add_argument("--symbols", action="store_true", help="include every symbol of the ranked files in JSON")
    p.add_argument("--no-git", action="store_true", help="skip git churn and co-change features")
    p.add_argument("--history-rev", default=None, help="compute churn/co-change only up to this revision")
    p.add_argument("--git-max-commits", type=int, default=300, help="maximum commits read from git log")
    p.add_argument("--version", action="version", version=f"code_xray {VERSION}")
    return p


def main(argv: list[str] | None = None) -> int:
    """CLI entry point; returns 0 on success and 2 on usage/IO errors."""
    args = build_arg_parser().parse_args(argv)
    try:
        idx = RepoIndex.build(args.root, history_rev=args.history_rev, use_git=not args.no_git,
                              max_history=args.git_max_commits)
    except (FileNotFoundError, OSError) as exc:
        print(f"code_xray: {exc}", file=sys.stderr)
        return 2
    top = None if args.all else max(1, args.top)
    if args.json:
        doc = idx.to_dict(args.query or None, top=top or len(idx.files), include_symbols=args.symbols)
        print(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    else:
        print(idx.format_table(args.query or None, top=top or len(idx.files)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
