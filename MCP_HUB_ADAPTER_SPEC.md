# MCP-Hub Adapter Spec — `code-rigor`

> **Goal:** let an existing MCP host (e.g. a personal MCP hub server) expose this standalone repo
> **without duplicating a single gate rule**. The hub is a *thin wrapper*: 1 tool, 1 prompt, 1 resource,
> and a subprocess call into `gates/code_rigor.py --format json`.

## 0. Boundary rules

1. **The repo is the source of truth.** Gate logic, thresholds, classic citations and fix strings live only in
   `gates/code_rigor.py`. The adapter must not re-implement, re-word or "improve" findings.
2. **Read-only.** The adapter never writes to the inspected repository and never passes `--fix` (there is none).
3. **Sandboxed paths.** Resolve every requested path under the configured repo root; reject `..`, absolute paths,
   symlinks escaping the root, and hidden VCS dirs. Cap the number of files (default 500).
4. **No network.** `code_rigor.py` is stdlib-only and offline.
5. **Bounded output.** Default `--brief` (top 5 findings). Truncate to 8 KB; full report may be returned as a file
   resource if the host supports attachments.
6. **Pin a version.** Adapter config pins the repo tag/commit and exposes `code_rigor_version` in its tool metadata.

## 1. Tool: `code_rigor_check`

**Description (copy verbatim):**
> Run deterministic anti-vibe-coding gates (CS fundamentals) over source files. Returns line-level findings with a one-line fix and classic source. Read-only. Use before committing or reviewing code.

**Input schema**

```json
{
  "type": "object",
  "required": ["paths"],
  "properties": {
    "paths": {
      "type": "array",
      "items": {"type": "string"},
      "description": "Workspace-relative files or directories to check (e.g. [\"src\"])"
    },
    "brief": {"type": "boolean", "default": true},
    "strict": {"type": "boolean", "default": false},
    "format": {"enum": ["text", "json", "agents"], "default": "text"}
  },
  "additionalProperties": false
}
```

**Execution (pseudo-code)**

```python
def code_rigor_check(paths, brief=True, strict=False, format="text"):
    safe = [resolve_under_repo_root(p) for p in paths]   # reject escaping paths
    if len(collect(safe)) > MAX_FILES: raise ToolError("too many files; narrow paths")
    cmd = [PYTHON, "-I", f"{REPO}/gates/code_rigor.py", "check", *safe, "--format", format]
    if brief: cmd.append("--brief")
    if strict: cmd.append("--strict")
    proc = run(cmd, timeout=30, cwd=REPO, env={"PATH": "/usr/bin:/bin"})
    if proc.returncode == 2: raise ToolError(proc.stderr)
    text = proc.stdout[:8192]
    return {"exit_code": proc.returncode, "report": text}
```

**Return content**

- `isError = exit_code == 1` is acceptable only if the host renders it as a normal tool result (a failing gate is a valid result, not a transport error). Recommended: always `isError=false`, and put `exit_code` in the text header.
- Text form: exactly what `code_rigor.py` prints (findings + `NEXT:` line).
- JSON form: **must validate** against `schemas/gate_report.schema.json`.

## 2. Prompt: `code_rigor_precheck`

A host-side prompt template that embeds **only**:

1. The 5-step loop from `skills/code-rigor/SKILL.md` (contract → structure → slice → gate → verify).
2. The gate-catalogue table (gate id → rule → fix).
3. Instruction: “Before declaring a coding task done, call `code_rigor_check` on the touched paths; fix the top finding; re-run until exit 0. Do not silence a gate by weakening contracts or exception handling.”

Do **not** paste `classics.md` into the prompt; expose it as a resource and load on demand.

Prompt inputs: `{paths, language}` (language optional; default answer language).

## 3. Resource: `code_rigor://catalogue`

Returns the output of `python3 gates/code_rigor.py list` (gate id, title, rule, classic citation) plus the current
threshold defaults (`gates/code_rigor.py` `DEFAULT_CONFIG`; export a small `code_rigor.py catalog --json` if the host
wants structured data). Resource is read-only and cacheable per pinned version.

## 4. Example exchange

```
user:  Check src/ before I commit
assistant → tool code_rigor_check {"paths": ["src"], "brief": true}
tool ← exit_code=1
        src/db.py:41 ERROR G4_SQL_UNSAFE: SQL is built by string interpolation in `.execute(...)` (injection risk).
            FIX: Pass values as parameters: `cur.execute('SELECT ... WHERE id = ?', (user_id,))`; never format SQL strings.
        code-rigor v0.1.0: 1 error(s), 2 warning(s) in 14 file(s)
        NEXT: fix src/db.py:41 [G4_SQL_UNSAFE] — Pass values as parameters ... Then re-run: python3 gates/code_rigor.py check src/db.py
assistant: fixes src/db.py line 41, re-runs code_rigor_check on ["src/db.py"], then reports the exit 0 result.
```

## 5. What the adapter must NOT do

- ❌ Re-implement or "translate" a gate rule in prompt text.
- ❌ Edit files, auto-fix, or suppress findings.
- ❌ Send repository contents to any remote service.
- ❌ Return only counts — the `NEXT:` line and `FIX:` lines are the actionable payload.

## 6. Wiring checklist for a hub maintainer

- [ ] Add `code-rigor` as a pinned git submodule or release tarball under `adapters/code_rigor/`.
- [ ] Register tool `code_rigor_check` (schema above).
- [ ] Register prompt `code_rigor_precheck`.
- [ ] Register resource `code_rigor://catalogue`.
- [ ] Add a smoke test: fixture `bad_vibe.py` → exit 1 with ≥5 errors; `clean_cs.py` → exit 0 with 0 warnings.
- [ ] Surface `code_rigor_version` in the hub's status/health output.
