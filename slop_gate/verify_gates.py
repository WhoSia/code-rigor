#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# code-rigor: ignore-file G1_NESTED_SCAN — prose scan: linear passes over one document bounded by document length, not algorithmic input data.
"""verify_gates.py — slop_gate v1.2.1 revision guard (stdlib only, read-only).

Three deterministic guards that sit after a revision pass (ATLAS §5 T3 · §6):

  1. Single-pass revision cap — one full revision pass is the ceiling.  A second
     pass is allowed only with new evidence AND a judge from a different model
     family (or a human A/B read).  Grounded in Lee, Fisher & Levinstein 2026
     (arXiv:2612.40127): humans chose the deeply revised endpoint only 8.0% of
     the time while Claude judges chose it 98–100% and GPT judges 69–86%.
  2. Semantic-marker diff — 8 marker classes (negation, deontic, possibility,
     supposition, schedule, still, confirmation, completion).  A marker that
     drops between the before and after text is an error; a marker that is added
     is a warning.  Clean-room re-implementation of the `--pair` meaning-marker
     idea from korean-auditor (N-28); no code copied.
  3. Over-edit check — a sentence of >= 150 characters that changes >= 30% by
     character similarity gets `over_edit` (warn); a whole-text change >= 50%
     gets `over_edit_global` (error).

CLI:
    python3 slop_gate/verify_gates.py --before OLD.md --after NEW.md
    python3 slop_gate/verify_gates.py --passes 2 --new-evidence \\
        --reviser-family claude --judge-family gpt
    Options: --strict (warnings fail too) · --json PATH ('-' = stdout) · --quiet

Exit codes: 0 = no error (warnings allowed unless --strict), 1 = error, 2 = usage/IO.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import flattening_signals as fs  # noqa: E402
import slop_lint_v1 as base  # noqa: E402

VERSION = "1.2.1"

# 8 semantic marker classes (korean-auditor --pair lists 부정/못/당위/가능/추정/예정/아직/확인/완료;
# 부정 and 못 are merged into `negation` so the guard exposes eight classes).
SEMANTIC_MARKERS: dict[str, dict[str, str]] = {
    "negation": {
        "label": "부정·못",
        "pattern": (
            r"(?:지\s*않|않는다|않았다|않은|않을|않아|않고|않으며|않지만|않습니다|않았"
            r"|아니다|아닌|아닙니다|아니었다|아니라|아니게"
            r"|못하다|못한다|못했다|못할|못한|못해|못\s*[가-힣]"
            r"|없다|없는|없을|없어|없음|없습니다|없었다|없고|없게)"
            r"|\b(?:not|no|never|none|nothing|cannot|can't|won't|don't|doesn't|didn't"
            r"|isn't|aren't|wasn't|weren't|without)\b"
        ),
    },
    "deontic": {
        "label": "당위",
        "pattern": (
            r"(?:어야|아야|여야|해야)\s*(?:한다|합니다|했다|하며|하고|하는|할|함|하세요|해요|해"
            r"|된다|됩니다|한다는|하므로|하지만|하면|하겠|하기|하여|하죠)"
            r"|(?:어야|아야|여야|해야)만|필요가?\s*있|필요하다|필요합니다|요구된다|요구됩니다"
            r"|시급하다|바람직하다"
            r"|\b(?:must|should|shall|ought\s+to|need\s+to|required\s+to)\b"
        ),
    },
    "possibility": {
        "label": "가능",
        "pattern": (
            r"수\s*있|가능하다|가능합니다|가능성이|가능해"
            r"|\b(?:can|could|may|might|possible|possibly|able\s+to)\b"
        ),
    },
    "supposition": {
        "label": "추정",
        "pattern": (
            r"것으로\s*(?:보인다|보입니다|보였다|판단|추정|여겨|예상|생각)|것\s*같다|것\s*같습니다"
            r"|듯하다|듯싶|듯\s*싶|판단된다|판단됩니다|여겨진다|추정된다|추정합니다|추정했다"
            r"|해석된다|기대된다|우려된다|로\s*보인다|로\s*보입니다|으로\s*보인다|으로\s*보입니다"
            r"|\b(?:seems?|appears?|suggests?|likely|probably|presumably)\b"
        ),
    },
    "schedule": {
        "label": "예정",
        "pattern": (
            r"(?:할|될|하기로)\s*예정|예정이다|예정입니다|예정이었다|예정된다|예정됐다"
            r"|예정되었다|예정에\s*있다|계획이다|계획입니다|계획했다"
        ),
    },
    "still": {
        "label": "아직",
        "pattern": r"아직|여전히|미처|\b(?:still|yet)\b",
    },
    "confirmation": {
        "label": "확인",
        "pattern": (
            r"확인(?:하다|한다|했다|합니다|되었|됐다|된|해|하며|하고|하면|함)"
            r"|확인된다|확인됐다|확인되었다|검증되었다|검증됐다|검증한다|검증하다"
        ),
    },
    "completion": {
        "label": "완료",
        "pattern": (
            r"완료(?:하다|한다|했다|합니다|되었|됐|된|해|되고|되다)"
            r"|완료된다|완료됐다|완료되었다|마쳤다|마치었다|끝냈다|마무리했다|마무리되었다|마무리됐다"
        ),
    },
}

DEFAULT_MIN_CHARS = 150
DEFAULT_OVER_EDIT_RATIO = 0.30
DEFAULT_GLOBAL_MAX = 0.50


def _finding(rule: str, severity: str, message: str, fix: str,
             detail: dict[str, Any]) -> dict[str, Any]:
    return {"rule": rule, "severity": severity, "message": message, "fix": fix, "detail": detail}


def count_markers(text: str) -> dict[str, int]:
    """Return the occurrence count of each of the 8 semantic marker classes (quotes excluded)."""
    stripped = fs.strip_quoted(text)
    return {key: len(re.findall(spec["pattern"], stripped)) for key, spec in SEMANTIC_MARKERS.items()}


def semantic_marker_diff(before: str, after: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Compare the 8 semantic marker counts between the original and the revised text."""
    b = count_markers(before)
    a = count_markers(after)
    findings: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    for key, spec in SEMANTIC_MARKERS.items():
        metrics[key] = {"before": b[key], "after": a[key]}
        if a[key] < b[key]:
            findings.append(_finding(
                "meaning_marker_dropped", "error",
                f"의미 표지 '{spec['label']}' 감소: {b[key]}→{a[key]} — 윤문 중 의미가 손실되었을 수 있습니다",
                "원문의 의미 표지를 복원하거나, 바꾼 이유를 문장에 분명히 적으세요.",
                {"marker": key, "label": spec["label"], "before": b[key], "after": a[key]}))
        elif a[key] > b[key]:
            findings.append(_finding(
                "meaning_marker_added", "warn",
                f"의미 표지 '{spec['label']}' 추가: {b[key]}→{a[key]} — 없던 단정·의무가 끼어들었는지 확인",
                "원문에 없던 주장·의무·추정을 보태지 마세요.",
                {"marker": key, "label": spec["label"], "before": b[key], "after": a[key]}))
    return metrics, findings


def _split_sentences(text: str) -> list[str]:
    spans = base.sentence_spans(text)
    out: list[str] = []
    for s, e in spans:
        sent = re.sub(r"\s+", " ", text[s:e]).strip()
        if sent:
            out.append(sent)
    return out


def over_edit_findings(before: str, after: str, *, min_chars: int = DEFAULT_MIN_CHARS,
                       ratio_warn: float = DEFAULT_OVER_EDIT_RATIO,
                       global_max: float = DEFAULT_GLOBAL_MAX) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Flag sentence-level over-editing (>=30% on >=150 chars) and a >=50% whole-text rewrite."""
    sb = _split_sentences(before)
    sa = _split_sentences(after)
    findings: list[dict[str, Any]] = []
    sm = difflib.SequenceMatcher(None, sb, sa, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "replace":
            continue
        for k in range(min(i2 - i1, j2 - j1)):
            b = sb[i1 + k]
            a = sa[j1 + k]
            if len(b) < min_chars:
                continue
            ratio = 1.0 - difflib.SequenceMatcher(None, b, a, autojunk=False).ratio()
            if ratio >= ratio_warn:
                findings.append(_finding(
                    "over_edit", "warn",
                    f"{len(b)}자 문장이 {ratio:.0%} 바뀜 (기준 ≥{ratio_warn:.0%}·{min_chars}자+) — 과잉 편집 후보",
                    "문장을 통째로 다시 쓰지 말고 필요한 부분만 고치세요(의미·수치 보존).",
                    {"before_chars": len(b), "after_chars": len(a),
                     "change_ratio": round(ratio, 3),
                     "before": b[:80], "after": a[:80]}))
    nb = re.sub(r"\s+", " ", before).strip()
    na = re.sub(r"\s+", " ", after).strip()
    if nb or na:
        global_ratio = 1.0 - difflib.SequenceMatcher(None, nb, na, autojunk=False).ratio()
    else:
        global_ratio = 0.0
    if global_ratio >= global_max:
        findings.append(_finding(
            "over_edit_global", "error",
            f"전체 변경률 {global_ratio:.0%} (기준 ≥{global_max:.0%}) — 통째 다시쓰기 수준",
            "초안을 버리고 다시 쓰지 마세요. 1회 윤문 상한 안에서 국소 수정만 하세요.",
            {"global_change_ratio": round(global_ratio, 3), "threshold": global_max}))
    metrics = {"sentences_before": len(sb), "sentences_after": len(sa),
               "global_change_ratio": round(global_ratio, 3)}
    return metrics, findings


def check_revision_cap(passes: int = 1, *, new_evidence: bool = False,
                       reviser_family: str | None = None, judge_family: str | None = None,
                       max_passes: int = 1) -> list[dict[str, Any]]:
    """Single-pass revision cap: 1 full pass; a 2nd only with new evidence + cross-family judge."""
    findings: list[dict[str, Any]] = []
    if passes <= max_passes:
        return findings
    if passes > max_passes + 1 or not new_evidence:
        findings.append(_finding(
            "revision_cap_exceeded", "error",
            f"전체 윤문 {passes}회 — 상한 {max_passes}회 (2회째는 새 증거 + 다른 모델 계열 심판일 때만)",
            "윤문을 멈추고 초안과 현재본을 사람에게 A/B로 보여 주세요. 새 증거 없이 다시 고치지 마세요.",
            {"passes": passes, "max_passes": max_passes, "new_evidence": new_evidence,
             "sources": ["N-07"]}))
        return findings
    same_family = (judge_family is None or reviser_family is None
                   or judge_family.strip().lower() == reviser_family.strip().lower())
    if same_family:
        findings.append(_finding(
            "cross_family_judge_required", "error",
            "2회째 윤문에는 다른 모델 계열 심판이 필요합니다 (같은 계열 심판은 끝없는 퇴고를 고릅니다)",
            "작성·윤문 계열과 다른 계열의 심판을 붙이거나, 사람이 소리 내어 읽고 A/B로 판단하세요.",
            {"passes": passes, "reviser_family": reviser_family, "judge_family": judge_family,
             "sources": ["N-07"]}))
    return findings


def _read(path: str) -> str:
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"파일을 찾을 수 없음: {p}")
    try:
        return p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return p.read_text(encoding="cp949", errors="replace")


def format_report(rep: dict[str, Any]) -> str:
    out: list[str] = []
    out.append(f"verify_gates v{rep['version']} · before={rep['before']} after={rep['after']} · "
               f"revision pass={rep['revision']['passes']}")
    out.append(f"{rep['status']} · errors={rep['error_count']} warnings={rep['warn_count']}")
    if rep.get("metrics"):
        m = rep["metrics"]
        if "global_change_ratio" in m:
            out.append(f"  global_change_ratio={m['global_change_ratio']:.2f} · "
                       f"sentences {m['sentences_before']}→{m['sentences_after']}")
    if rep["findings"]:
        out.append("FINDINGS (severity · rule · message → fix):")
        for f in rep["findings"]:
            tag = "ERR " if f["severity"] == "error" else "WARN"
            out.append(f"  {tag} [{f['rule']}] {f['message']} → {f['fix']}")
    else:
        out.append("위반 0 — 통과")
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="verify_gates.py",
                                description="slop_gate v1.2.1 퇴고 가드: 1회 상한 + 의미표지 8종 diff + 과잉 편집 30%")
    p.add_argument("--before", metavar="PATH", default=None, help="원문 경로")
    p.add_argument("--after", metavar="PATH", default=None, help="윤문본 경로")
    p.add_argument("--passes", type=int, default=1, help="요청한 전체 윤문 횟수 (기본 1)")
    p.add_argument("--new-evidence", action="store_true", help="2회째 윤문을 정당화하는 새 증거가 있음")
    p.add_argument("--reviser-family", default=None, help="윤문한 모델 계열 (예: claude)")
    p.add_argument("--judge-family", default=None, help="심판 모델 계열 (윤문 계열과 달라야 함)")
    p.add_argument("--strict", action="store_true", help="warn도 실패로 처리")
    p.add_argument("--json", metavar="PATH", help="기계용 JSON 리포트 저장 ('-'면 stdout)")
    p.add_argument("--quiet", action="store_true", help="터미널 출력 생략")
    p.add_argument("--version", action="version", version=f"verify_gates.py {VERSION}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if (args.before is None) != (args.after is None):
        print("[verify_gates] --before와 --after는 함께 줘야 합니다.", file=sys.stderr)
        return 2

    findings: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    if args.before and args.after:
        try:
            before = _read(args.before)
            after = _read(args.after)
        except FileNotFoundError as exc:
            print(f"[verify_gates] {exc}", file=sys.stderr)
            return 2
        marker_metrics, marker_findings = semantic_marker_diff(before, after)
        edit_metrics, edit_findings = over_edit_findings(before, after)
        metrics.update(marker_metrics)
        metrics.update(edit_metrics)
        findings.extend(marker_findings)
        findings.extend(edit_findings)

    findings.extend(check_revision_cap(
        args.passes, new_evidence=args.new_evidence,
        reviser_family=args.reviser_family, judge_family=args.judge_family))

    errors = [f for f in findings if f["severity"] == "error"]
    warns = [f for f in findings if f["severity"] == "warn"]
    report: dict[str, Any] = {
        "tool": "verify_gates.py",
        "version": VERSION,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "before": args.before,
        "after": args.after,
        "revision": {"passes": args.passes, "new_evidence": bool(args.new_evidence),
                     "reviser_family": args.reviser_family, "judge_family": args.judge_family},
        "status": "FAIL" if errors else "PASS",
        "error_count": len(errors),
        "warn_count": len(warns),
        "metrics": metrics,
        "findings": findings,
    }
    if not args.quiet:
        print(format_report(report), file=sys.stderr if args.json == "-" else sys.stdout)
    if args.json and args.json != "-":
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
    elif args.json == "-":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    failed = bool(errors) or (args.strict and bool(warns))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
