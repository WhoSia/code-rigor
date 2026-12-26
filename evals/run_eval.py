#!/usr/bin/env python3
"""Before/after eval: prove the skill changes agent output, not just words.

Runs gates/code_rigor.py on evals/fixtures/bad_vibe.py and evals/fixtures/clean_cs.py,
prints a Markdown table of gate hits, and exits non-zero if the expected separation fails.

Usage: python3 evals/run_eval.py [--json]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GATE = ROOT / "gates" / "code_rigor.py"


def run(path: Path) -> dict:
    p = subprocess.run([sys.executable, str(GATE), "check", str(path), "--format", "json"],
                       capture_output=True, text=True, timeout=60)
    data = json.loads(p.stdout)
    data["returncode"] = p.returncode
    return data


def main() -> int:
    bad = run(HERE / "fixtures" / "bad_vibe.py")
    clean = run(HERE / "fixtures" / "clean_cs.py")

    bad_gates = sorted({f["gate"] for f in bad["findings"]})
    clean_gates = sorted({f["gate"] for f in clean["findings"]})

    if "--json" in sys.argv:
        print(json.dumps({"before": bad, "after": clean}, ensure_ascii=False, indent=1))
    else:
        print("| fixture | errors | warnings | gates hit | exit |")
        print("|---|---:|---:|---|---:|")
        print(f"| `bad_vibe.py` (before) | {bad['summary']['errors']} | {bad['summary']['warnings']} | {', '.join(bad_gates)} | {bad['returncode']} |")
        print(f"| `clean_cs.py` (after) | {clean['summary']['errors']} | {clean['summary']['warnings']} | {', '.join(clean_gates) or '—'} | {clean['returncode']} |")

    ok = bad["summary"]["errors"] >= 5 and clean["summary"]["errors"] == 0 and clean["summary"]["warnings"] == 0
    print("EVAL PASS" if ok else "EVAL FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
