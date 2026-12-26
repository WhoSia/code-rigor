#!/usr/bin/env python3
"""Tier-2 trigger check (free, lexical): positive prompts must rank this skill #1 vs distractors,
negative prompts must not. Approximation of semantic routing; Tier-3 behavioral runs are optional.

Usage: python3 evals/trigger_check.py
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKEN_RE = re.compile(r"[a-z0-9_]+")
STOP = {"the", "a", "an", "to", "of", "and", "or", "for", "in", "on", "with", "this", "that", "is", "it", "my", "your", "when", "use", "as", "at", "by", "from", "be", "are", "not", "do"}


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOP and len(t) > 1]


def scores(prompt: str, docs: dict[str, str]) -> dict[str, float]:
    p = Counter(tokens(prompt))
    out: dict[str, float] = {}
    for name, doc in docs.items():
        d = Counter(tokens(doc))
        dot = sum(p[t] * (1 + math.log(d[t])) for t in p if d[t])
        norm = math.sqrt(sum(v * v for v in p.values())) * math.sqrt(sum((1 + math.log(v)) ** 2 for v in d.values())) or 1.0
        out[name] = dot / norm
    return out


def main() -> int:
    case = json.loads((HERE / "cases" / "trigger.json").read_text(encoding="utf-8"))
    docs = {"code-rigor": case["description"], **case["distractors"]}
    pos_ok = 0
    for q in case["positive"]:
        s = scores(q, docs)
        top = max(s, key=s.get)
        ok = top == "code-rigor"
        pos_ok += ok
        print(f"{'PASS' if ok else 'FAIL'} pos: {q!r} -> {top} ({s[top]:.3f})")
    neg_ok = 0
    for q in case["negative"]:
        s = scores(q, docs)
        ok = max(s, key=s.get) != "code-rigor" or s["code-rigor"] < 0.15
        neg_ok += ok
        print(f"{'PASS' if ok else 'FAIL'} neg: {q!r} -> top={max(s, key=s.get)} code_rigor={s['code-rigor']:.3f}")
    total = len(case["positive"]) + len(case["negative"])
    passed = pos_ok + neg_ok
    print(f"trigger_check: {passed}/{total} (pos {pos_ok}/{len(case['positive'])}, neg {neg_ok}/{len(case['negative'])})")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
