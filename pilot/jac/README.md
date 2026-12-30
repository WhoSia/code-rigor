# Jac — G8 tree fan-out as a graph walker

`tree_entropy.jac` models a directory tree as a Jac graph (`Dir` nodes, typed `Child`
edges) and uses an Object-Spatial walker, `FanoutAudit`, to flag directories whose
out-degree exceeds `max_fanout` (15) — the `root_fanout` rule of `G8_TREE_ENTROPY`.

## Files

- `tree_entropy.jac` — `edge Child: Dir --> Dir`, `node Dir { has path }`, `walker FanoutAudit`,
  and a `with entry:__main__` demo tree (`/repo/src` has 16 children, `/repo/tests` has 15)
- `.gitignore` — `.jac/`, `__jac_gen__/`

## What was run (2026-12-30, Linux x86_64)

Toolchain: `jaclang 0.16.7` in an isolated Python 3.14 venv (`uv pip install jaclang`).

```text
$ jac check tree_entropy.jac   # tree_entropy.jac PASSED [100%] (1 passed in 0.66s)
$ jac run tree_entropy.jac
['AUDIT /repo/src: fanout 16 exceeds max 15']
reports: [['AUDIT /repo/src: fanout 16 exceeds max 15']]
```

## Limits

- `jac run` persists the graph in `.jac/` under the working directory; a second run
  without deleting `.jac/` duplicates the nodes and the finding. Delete `.jac/` (or run
  `jac clean --all` in a project) before re-running for a deterministic result.
- Only the walker report is asserted by eye; there is no `jac test` suite in this pilot.
