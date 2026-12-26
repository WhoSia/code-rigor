# adapters/mcp-hub — thin wrapper only

This folder is intentionally empty of gate logic. The hub adapter is a **1-tool / 1-prompt / 1-resource** wrapper
around `gates/code_rigor.py`. See the repository root `MCP_HUB_ADAPTER_SPEC.md` for:

- the `code_rigor_check` tool schema and sandboxed execution rules,
- the `code_rigor_precheck` prompt template,
- the `code_rigor://catalogue` resource,
- and the checklist for wiring the pinned release into an MCP hub.

Canonical smoke test for any adapter build:

```bash
python3 gates/code_rigor.py check evals/fixtures/bad_vibe.py --format json   # exit 1, errors >= 5
python3 gates/code_rigor.py check evals/fixtures/clean_cs.py --strict       # exit 0
```
