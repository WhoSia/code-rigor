#!/usr/bin/env python3
"""tree_entropy.py — G8_TREE_ENTROPY: deterministic directory/archive layout gate.

Stdlib only (Python 3.10+). Read-only: walks a directory or reads a tree JSON manifest.
Driven by `python3 gates/code_rigor.py check-tree <dir|manifest.json> [...]`.

Sub-checks (all findings carry gate G8_TREE_ENTROPY and line 1 — a path has no line):

    root_fanout         top-level entries > max_fanout (default 15)              error
    missing_entry       no 00_INDEX / README / 00_START_HERE at the root         error
    dup_archive         two or more sibling archive buckets at the root          error
    nfd_drift           a name is stored as NFD Jamo, not NFC                    error
    name_collision      two names in one directory collapse to one NFC+fold key  error
    dup_filename        the same NFC+casefolded basename appears in >1 directory warning
    scan_dup_candidate  different md5 but same page_count or similar title
                        (manifest metadata; cross-verify before any dedup)       warning

A tree JSON manifest is either flat (`{"entries": [{"path": ..., "md5": ..., "page_count": ...}]}`)
or nested (`{"tree": {"name": "LAB", "children": [...]}}`). Metadata keys other than
path/name/type/kind/children are carried through to the scan-duplicate check.
"""
from __future__ import annotations

import ctypes
import difflib
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

import code_rigor as cr

GATE = "G8_TREE_ENTROPY"
CANONICAL_ENTRY_PREFIXES = ("00_index", "readme", "00_start_here")
ARCHIVE_RE = re.compile(r"archive", re.I)
SCAN_NOISE_RE = re.compile(r"(스캔본?|scan(?:ned)?|copy|복사본|final|최종|\(\d+\)|\[\d+\])", re.I)
NON_WORD_RE = re.compile(r"[^\w]+", re.UNICODE)
_NODE_KEYS = {"name", "path", "type", "kind", "children", "is_dir"}

FIX_FANOUT = ("Group root entries into the 00-90 buckets (00_INDEX, 01_ACTIVE, 02_EVIDENCE, "
              "03_DATA_IMMUTABLE, 90_ARCHIVE) so fan-out stays <= max_fanout; move older material under "
              "90_ARCHIVE/{YYYY or version}.")
FIX_ENTRY = ("Add 00_INDEX.md at the root (README.md / 00_START_HERE.md are also accepted) linking every "
             "00-90 bucket.")
FIX_ARCHIVE = ("Keep a single archive bucket (90_ARCHIVE); nest every older bucket under it by year or "
               "version (90_ARCHIVE/{YYYY or version}).")
FIX_SCAN = ("Do not dedup or delete on md5/title alone: cross-check page_count + perceptual_hash (dHash/pHash) "
            "+ sample_ocr_digest (page-1 OCR text digest). Identical on all three -> same scan (keep one "
            "canonical, archive the other); otherwise keep both and record the cross-check in the manifest.")


@dataclass
class TreeEntry:
    """One node of a tree: POSIX-style path relative to the root, basename, kind and metadata."""

    path: str
    name: str
    kind: str  # "file" | "dir"
    meta: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- collection

def collect_tree(root: str, cfg: dict[str, Any]) -> list[TreeEntry]:
    """Walk `root` read-only; return every non-hidden file/dir as TreeEntry, sorted by path."""
    if not os.path.isdir(root):
        raise FileNotFoundError(root)
    skip = set(cfg.get("skip_dirs", []))
    out: list[TreeEntry] = []
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in skip and not d.startswith("."))
        rel = os.path.relpath(cur, root)
        prefix = "" if rel == "." else rel.replace(os.sep, "/")
        out.extend(TreeEntry(f"{prefix}/{d}" if prefix else d, d, "dir") for d in dirs)
        out.extend(TreeEntry(f"{prefix}/{f}" if prefix else f, f, "file")
                   for f in sorted(files) if not f.startswith("."))
    out.sort(key=lambda e: e.path)
    return out


def load_manifest(path: str) -> list[TreeEntry]:
    """Read a tree JSON manifest from `path` and return its TreeEntry rows (raises OSError/ValueError)."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return manifest_entries(data)


def manifest_entries(data: Any) -> list[TreeEntry]:
    """Build a sorted TreeEntry list from a flat (`entries`) or nested (`name`/`children`) manifest."""
    flat: dict[str, tuple[str, dict[str, Any]]] = {}
    stack: list[tuple[dict[str, Any], str]] = []
    if isinstance(data, list):
        for item in data:
            _add_flat_item(flat, item)
    elif isinstance(data, dict) and isinstance(data.get("entries"), list):
        for item in data["entries"]:
            _add_flat_item(flat, item)
    elif isinstance(data, dict):
        _seed_nested_root(stack, data)
    _drain_stack(flat, stack)
    return _with_parent_dirs(flat)


def _seed_nested_root(stack: list[tuple[dict[str, Any], str]], data: dict[str, Any]) -> None:
    """Queue the root's children for a nested manifest ({'tree': node} or a node with children)."""
    if isinstance(data.get("tree"), dict):
        _push_children(stack, data["tree"], "")
    elif isinstance(data.get("children"), list):
        _push_children(stack, data, "")
    else:
        stack.append((data, ""))


def _drain_stack(flat: dict[str, tuple[str, dict[str, Any]]], stack: list[tuple[dict[str, Any], str]]) -> None:
    """Pop every queued nested node, record it, and queue its children under its path."""
    while stack:
        node, prefix = stack.pop()
        name = str(node.get("name") or node.get("path") or "").strip("/").replace("\\", "/")
        full = f"{prefix}/{name}" if prefix and name else (name or prefix)
        if full:
            _record_node(flat, full.strip("/"), node)
        _push_children(stack, node, full)


def _push_children(stack: list[tuple[dict[str, Any], str]], node: dict[str, Any], prefix: str) -> None:
    """Push a root node's child dicts onto the manifest stack under `prefix` (the root name is the label)."""
    children = node.get("children") or []
    if isinstance(children, list):
        stack.extend((child, prefix) for child in children if isinstance(child, dict))


def _add_flat_item(flat: dict[str, tuple[str, dict[str, Any]]], item: Any) -> None:
    """Record one flat manifest item (a path string or an entry dict with path/name)."""
    if isinstance(item, str):
        path = item.strip("/").replace("\\", "/")
        if path:
            flat[path] = ("dir" if item.endswith("/") else "file", {})
        return
    if not isinstance(item, dict):
        return
    path = str(item.get("path") or item.get("name") or "").strip("/").replace("\\", "/")
    if not path:
        return
    kind = str(item.get("type") or item.get("kind") or ("dir" if item.get("is_dir") else "file")).lower()
    kind = "dir" if kind in ("dir", "directory", "folder") else "file"
    flat[path] = (kind, {k: v for k, v in item.items() if k not in _NODE_KEYS})


def _record_node(flat: dict[str, tuple[str, dict[str, Any]]], full: str, node: dict[str, Any]) -> None:
    """Record one nested manifest node; children present and no explicit type means a directory."""
    kind = str(node.get("type") or node.get("kind") or ("dir" if node.get("children") else "file")).lower()
    kind = "dir" if kind in ("dir", "directory", "folder") else "file"
    flat[full] = (kind, {k: v for k, v in node.items() if k not in _NODE_KEYS})


def _with_parent_dirs(flat: dict[str, tuple[str, dict[str, Any]]]) -> list[TreeEntry]:
    """Expand relative paths into entries plus implicit parent-directory rows, sorted by path."""
    entries: dict[str, TreeEntry] = {}
    for path in sorted(flat):
        kind, meta = flat[path]
        _ensure_parents(entries, path)
        entries[path] = TreeEntry(path, path.rsplit("/", 1)[-1], kind, meta)
    return [entries[p] for p in sorted(entries)]


def _ensure_parents(entries: dict[str, TreeEntry], path: str) -> None:
    """Create implicit 'dir' rows for every ancestor prefix of `path` (no-op when already present)."""
    idx = path.rfind("/")
    if idx <= 0:
        return
    parent = path[:idx]
    if parent not in entries:
        _ensure_parents(entries, parent)
        entries[parent] = TreeEntry(parent, parent.rsplit("/", 1)[-1], "dir")


# ---------------------------------------------------------------- checks

def _finding(severity: str, path: str, message: str, fix: str) -> cr.Finding:
    """Build a G8 finding anchored at line 1 of `path`."""
    return cr._mk(GATE, severity, path, 1, message, fix)


def _top_level(entries: list[TreeEntry]) -> list[TreeEntry]:
    """Direct children of the root (paths without a slash), in path order."""
    return [e for e in entries if e.path.count("/") == 0]


def _nfc(name: str) -> str:
    """Return the NFC spelling of `name`."""
    return unicodedata.normalize("NFC", name)


def _norm_key(name: str) -> str:
    """Case-insensitive, NFC-normalized comparison key for a basename."""
    return _nfc(name).casefold()


def _is_canonical_entry_name(name: str) -> bool:
    """True when `name` is a canonical entry-point file name (never reported as a duplicate filename)."""
    return _nfc(name).lower().startswith(CANONICAL_ENTRY_PREFIXES)


def _check_fanout(entries: list[TreeEntry], root_label: str, cfg: dict[str, Any]) -> list[cr.Finding]:
    """root_fanout: the root's direct child count must stay within the B-tree fan-out budget."""
    max_fanout = int(cfg.get("max_fanout", 15))
    top = _top_level(entries)
    if len(top) <= max_fanout:
        return []
    sample = ", ".join(e.name for e in top[:8])
    msg = (f"root fan-out {len(top)} exceeds the B-tree budget {max_fanout}: flat root makes lookup O(n) "
           f"(first 8: {sample}).")
    return [_finding("error", root_label, msg, FIX_FANOUT)]


def _check_entry_point(entries: list[TreeEntry], root_label: str) -> list[cr.Finding]:
    """missing_entry: the root must expose one canonical entry point (00_INDEX / README / 00_START_HERE)."""
    if any(e.kind == "file" and _is_canonical_entry_name(e.name) for e in _top_level(entries)):
        return []
    msg = "no canonical entry point at the root (expected 00_INDEX.*, README.* or 00_START_HERE.*)."
    return [_finding("error", root_label, msg, FIX_ENTRY)]


def _check_archive_buckets(entries: list[TreeEntry], root_label: str) -> list[cr.Finding]:
    """dup_archive: at most one top-level archive bucket may exist (90_ARCHIVE only)."""
    buckets = sorted(e.name for e in _top_level(entries) if e.kind == "dir" and ARCHIVE_RE.search(e.name))
    if len(buckets) < 2:
        return []
    msg = (f"sibling archive buckets coexist at the root: {', '.join(buckets)} — the archive is split "
           "between two 'latest' copies.")
    return [_finding("error", root_label, msg, FIX_ARCHIVE)]


def _check_nfd_drift(entries: list[TreeEntry], root_label: str) -> list[cr.Finding]:
    """nfd_drift: any path component stored as NFD Jamo instead of NFC (macOS/Drive mojibake source)."""
    pairs = {(comp, e.path) for e in entries for comp in e.path.split("/")}
    first: dict[str, str] = {}
    for comp, path in pairs:
        cur = first.get(comp)
        if cur is None or len(path) < len(cur):
            first[comp] = path
    out: list[cr.Finding] = []
    for comp, path in sorted(first.items()):
        nfc = _nfc(comp)
        if nfc != comp:
            msg = (f"NFD Jamo-decomposed name {comp!r} != NFC {nfc!r}: byte-wise different from the NFC "
                   "spelling other tools compare against (macOS/Drive split or duplicate rows).")
            fix = (f"Rename to the NFC form {nfc!r} (unicodedata.normalize('NFC', name)), then re-sync the "
                   "index/manifest.")
            out.append(_finding("error", path, msg, fix))
    return out


def _check_duplicate_names(entries: list[TreeEntry], root_label: str) -> list[cr.Finding]:
    """name_collision (error, same directory) and dup_filename (warning, across directories)."""
    groups: dict[str, list[TreeEntry]] = {}
    for e in entries:
        if e.kind == "file":
            groups.setdefault(_norm_key(e.name), []).append(e)
    out: list[cr.Finding] = []
    for key in sorted(groups):
        group = groups[key]
        if len(group) < 2:
            continue
        out.extend(_collision_findings(group))
        if _is_canonical_entry_name(group[0].name):
            continue
        parents = {e.path.rpartition("/")[0] for e in group}
        if len(parents) < 2:
            continue
        shown = ", ".join(e.path for e in group[:4])
        more = f" (+{len(group) - 4} more)" if len(group) > 4 else ""
        msg = (f"duplicate filename '{group[0].name}' in {len(parents)} directories (NFC+casefold key "
               f"'{key}'): {shown}{more}.")
        fix = ("Keep one canonical copy; if they are different scans/documents, rename by date/version/source "
               "and index by content hash (md5) instead of basename alone.")
        out.append(_finding("warning", group[0].path, msg, fix))
    return out


def _collision_findings(group: list[TreeEntry]) -> list[cr.Finding]:
    """Same NFC+casefold key inside one directory: case-only twins or repeated manifest rows."""
    by_dir: dict[str, list[TreeEntry]] = {}
    for e in group:
        by_dir.setdefault(e.path.rpartition("/")[0], []).append(e)
    out: list[cr.Finding] = []
    for parent in sorted(by_dir):
        items = by_dir[parent]
        if len(items) < 2:
            continue
        names = sorted({e.name for e in items})
        if len(names) == 1:
            msg = f"duplicate manifest entry '{names[0]}' x{len(items)} in one directory."
            fix = "Keep one row per file; drop the repeated manifest entry."
        else:
            listed = " vs ".join(repr(n) for n in names[:4])
            msg = (f"names {listed} in one directory collapse to the same NFC+casefold key "
                   f"'{_norm_key(names[0])}' (case-insensitive filesystems / Drive merge or reject them).")
            fix = "Rename one so the NFC+casefold keys differ; do not rely on letter case to tell files apart."
        out.append(_finding("error", items[0].path, msg, fix))
    return out


# ---------------------------------------------------------------- duplicate-scan metadata

def _positive_int(value: Any) -> int | None:
    """Return `value` as a positive int, or None when absent/non-numeric/<=0."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _norm_title(text: str) -> str:
    """Normalize a title for similarity: NFC, casefold, drop extension and scan-noise tokens."""
    t = _nfc(text).casefold()
    t = SCAN_NOISE_RE.sub(" ", t)
    idx = t.rfind(".")
    if idx > 0 and len(t) - idx <= 5:
        t = t[:idx]
    return NON_WORD_RE.sub("", t)


def _scan_doc(entry: TreeEntry) -> dict[str, Any] | None:
    """Extract the duplicate-scan metadata of one file entry; None when the entry has no md5."""
    md5 = entry.meta.get("md5")
    if not isinstance(md5, str) or not md5:
        return None
    raw_title = entry.meta.get("title")
    p_hash = (entry.meta.get("perceptual_hash") or entry.meta.get("pHash") or entry.meta.get("dHash")
              or entry.meta.get("phash") or entry.meta.get("dhash"))
    ocr = entry.meta.get("sample_ocr_digest") or entry.meta.get("ocr_digest")
    return {
        "path": entry.path,
        "md5": md5.lower(),
        "pages": _positive_int(entry.meta.get("page_count", entry.meta.get("pages"))),
        "title": _norm_title(str(raw_title) if raw_title else entry.name),
        "p_hash": str(p_hash or ""),
        "ocr_digest": str(ocr or ""),
    }


_RUST_TITLE_SIMILAR = None
_RUST_TITLE_SIMILAR_TRIED = False


def _load_rust_title_similar(path: str):
    """Load `code_rigor_title_similar` from one cdylib path; None when it cannot be loaded."""
    try:
        fn = ctypes.CDLL(path).code_rigor_title_similar
    except (OSError, AttributeError):
        return None
    fn.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_double]
    fn.restype = ctypes.c_int
    return fn


def _rust_title_similar_fn():
    """ctypes handle of the optional Rust SequenceMatcher port (rust/title_similar.rs), or None for difflib."""
    global _RUST_TITLE_SIMILAR, _RUST_TITLE_SIMILAR_TRIED
    if _RUST_TITLE_SIMILAR_TRIED:
        return _RUST_TITLE_SIMILAR
    _RUST_TITLE_SIMILAR_TRIED = True
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.environ.get("CODE_RIGOR_RUST_LIB"),
                 os.path.join(here, os.pardir, "rust", "libcode_rigor_title_similar.so"),
                 "/tmp/code-rigor-title-similar.so"):
        if path and os.path.isfile(path):
            fn = _load_rust_title_similar(path)
            if fn is not None:
                _RUST_TITLE_SIMILAR = fn
                break
    return _RUST_TITLE_SIMILAR


def _title_similar(x: str, y: str, threshold: float) -> bool:
    """True when two normalized titles are equal or at least `threshold` similar (difflib ratio)."""
    if not x or not y:
        return False
    if x == y:
        return True
    if abs(len(x) - len(y)) > max(8, len(x) // 2):
        return False
    fn = _rust_title_similar_fn()
    if fn is not None:
        try:
            xb, yb = x.encode("utf-8"), y.encode("utf-8")
        except UnicodeEncodeError:
            xb = None
        if xb is not None:
            verdict = fn(xb, len(xb), yb, len(yb), float(threshold))
            if verdict >= 0:
                return verdict == 1
    return difflib.SequenceMatcher(None, x, y).ratio() >= threshold


def _scan_buckets(docs: list[dict[str, Any]]) -> dict[tuple[str, Any], list[dict[str, Any]]]:
    """Index docs by page_count, exact title and 6-char title block so only plausible pairs are compared."""
    buckets: dict[tuple[str, Any], list[dict[str, Any]]] = {}
    for d in docs:
        if d["pages"]:
            buckets.setdefault(("pages", d["pages"]), []).append(d)
    for d in docs:
        if d["title"]:
            buckets.setdefault(("title", d["title"]), []).append(d)
    for d in docs:
        if len(d["title"]) >= 6:
            buckets.setdefault(("block", d["title"][:6]), []).append(d)
    return buckets


def _is_scan_candidate(a: dict[str, Any], b: dict[str, Any], threshold: float) -> bool:
    """Different md5 + (same page_count or similar title), unless phash AND OCR digest both prove different docs."""
    if a["md5"] == b["md5"]:
        return False
    same_pages = a["pages"] is not None and a["pages"] == b["pages"]
    if not (same_pages or _title_similar(a["title"], b["title"], threshold)):
        return False
    phash_differs = bool(a["p_hash"]) and bool(b["p_hash"]) and a["p_hash"] != b["p_hash"]
    ocr_differs = bool(a["ocr_digest"]) and bool(b["ocr_digest"]) and a["ocr_digest"] != b["ocr_digest"]
    return not (phash_differs and ocr_differs)


def _scan_finding(a: dict[str, Any], b: dict[str, Any], threshold: float) -> cr.Finding:
    """Build the scan_dup_candidate warning for one candidate pair (a has the smaller path)."""
    shared: list[str] = []
    if a["pages"] is not None and a["pages"] == b["pages"]:
        shared.append(f"page_count={a['pages']}")
    if _title_similar(a["title"], b["title"], threshold):
        shared.append(f"title~{a['title'][:24]!r}")
    msg = (f"different md5 but shared {' + '.join(shared)}: '{a['path']}' ({a['md5'][:12]}…) vs "
           f"'{b['path']}' ({b['md5'][:12]}…) may be two scans of the same document.")
    return cr._mk(GATE, "warning", b["path"], 1, msg, FIX_SCAN)


def _bucket_pairs(group: list[dict[str, Any]], seen: set[tuple[str, str]], threshold: float) -> list[cr.Finding]:
    """Compare every pair inside one bucket once; emit one warning per candidate pair."""
    out: list[cr.Finding] = []
    if len(group) < 2:
        return out
    for a, b in combinations(group, 2):
        first, second = (a, b) if a["path"] <= b["path"] else (b, a)
        key = (first["path"], second["path"])
        if key in seen:
            continue
        seen.add(key)
        if _is_scan_candidate(first, second, threshold):
            out.append(_scan_finding(first, second, threshold))
    return out


def _scan_duplicate_findings(entries: list[TreeEntry], cfg: dict[str, Any]) -> list[cr.Finding]:
    """scan_dup_candidate: same page_count / similar title but different md5 in manifest metadata."""
    threshold = float(cfg.get("tree_title_similarity", 0.85))
    docs = [d for d in (_scan_doc(e) for e in entries if e.kind == "file") if d is not None]
    buckets = _scan_buckets(docs)
    seen: set[tuple[str, str]] = set()
    out: list[cr.Finding] = []
    for key in sorted(buckets):
        out.extend(_bucket_pairs(buckets[key], seen, threshold))
    out.sort(key=lambda f: (f.file, f.message))
    return out


# ---------------------------------------------------------------- orchestration

def tree_findings(entries: list[TreeEntry], root_label: str, cfg: dict[str, Any]) -> list[cr.Finding]:
    """Run every G8 sub-check on one tree; return findings in deterministic order."""
    out: list[cr.Finding] = []
    out.extend(_check_fanout(entries, root_label, cfg))
    out.extend(_check_entry_point(entries, root_label))
    out.extend(_check_archive_buckets(entries, root_label))
    out.extend(_check_nfd_drift(entries, root_label))
    out.extend(_check_duplicate_names(entries, root_label))
    out.extend(_scan_duplicate_findings(entries, cfg))
    return out


def _tree_next_action(findings: list[cr.Finding], rerun: str) -> str:
    """NEXT line for a tree run: fix the top finding, then re-run check-tree on the same target."""
    if not findings:
        return ("NEXT: clean — keep root fan-out <= max_fanout, one 00_INDEX entry point, one 90_ARCHIVE bucket; "
                "re-run after moving files.")
    top = sorted(findings, key=lambda f: (cr.SEVERITY_ORDER[f.severity], f.file, f.line, f.message))[0]
    return (f"NEXT: fix {top.file}:{top.line} [{top.gate}] — {top.fix} "
            f"Then re-run: python3 gates/code_rigor.py check-tree {rerun}")


def run_tree_check(paths: list[str], manifests: list[str], cfg: dict[str, Any]) -> cr.Report:
    """Run G8_TREE_ENTROPY over every directory and JSON manifest target; return a code-rigor Report."""
    targets: list[str] = [*paths, *manifests]
    if not targets:
        raise ValueError("check-tree needs a directory, a manifest path, or --manifest FILE")
    rep = cr.Report()
    for target in targets:
        if os.path.isdir(target):
            entries = collect_tree(target, cfg)
        elif os.path.isfile(target):
            entries = load_manifest(target)
        else:
            raise FileNotFoundError(target)
        rep.files_checked += sum(1 for e in entries if e.kind == "file")
        rep.findings.extend(tree_findings(entries, target, cfg))
    rep.findings.sort(key=lambda x: (cr.SEVERITY_ORDER[x.severity], x.file, x.line, x.gate, x.message))
    rep.errors = sum(1 for x in rep.findings if x.severity == "error")
    rep.warnings = sum(1 for x in rep.findings if x.severity == "warning")
    rerun = targets[0] if len(targets) == 1 else "<dir|manifest.json>"
    rep.next_action = _tree_next_action(rep.findings, rerun)
    return rep
