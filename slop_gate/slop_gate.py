#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# code-rigor: ignore-file G1_NESTED_SCAN — prose scan: linear passes over one document bounded by document length, not algorithmic input data.
"""slop_gate.py — 한·영 AI 슬롭 0토큰 하드 게이트 (stdlib only, Python 3.10+).

기존 `slop_lint_v1.py`(WhoSia/C3X slop_lint.py v1.0.0, vendored)의 마스킹·문단·문장
유틸을 재사용하고, 규칙과 임계값은 `rules_kr_en.json`이 단일 진실의 원천이다.

검사 그룹 (modes: paper | novel | email | shorts)
  workspace_terms   작업장 용어 누출 0건
  ko_forecast       예고문 금지 ("살펴보자", "방향이 잡혀", "그 답을 사례들이 줘" ...)
  ko_conclusion_buried  결론 선제시 (배경 상투어 도입·뒤로 미루기·끝에서만 결론)
  ko_causal_filler  "그래서/때문이다" 남발
  ko_translationese 번역투·어색한 피동
  ko_reference_break 앞 문장을 지시어로만 가리키는 끊김
  ko_flatness       단문 쪼개기·문장/문단 길이 균일(CV 저하)·종결 기능 반복·접속 표현 간격·어휘 틱
  ko_contrastive    "A가 아니라 B다" 도배
  ko_ai_cliche      한국어 AI 상투어
  en_cliche         영문 AI 상투어·과장 수식
  en_email          메일 상투어
  hedge             헤지 밀도
  cut_last_sentence 문단 끝 요약·격언·의의 선언
  ko_jeok           "~적" 남발
  su_can_run        "~할 수 있다" 연속

v1.2.1 (ATLAS §5–§6) 추가 규칙 — 모두 warn 전용, 자동 수정 없음:
  ko_em_dash_density       본문 줄표(—) 밀도 (제목·표·인용·코드 제외)
  ko_long_sentence_deficit 100자 이상 긴 문장 결핍
  ko_comma_density         쉼표/1k자 · 쉼표 포함 문장 비율
  ko_discourse_opener_tick 문두 '그다음'·'첫 번째는'·'이유가 여기 있다'·'편이 낫다'·'셈이다'
  ko_paper_excess_verb     paper 모드 시사하*·강조하* (인용 제외)
  en_slop_phrase           영문 소설·에세이 Antislop 상위 어구 40 + 단어 20
  en_contrastive_struct    It's not X it's Y / not just X but Y / worth noting / 헤지 / 감탄
  shorts_*                 --mode shorts: 같은 끝말 4문장 연속 · 구어 끝말 혼합 · 약어 표기
  narrative_flattening     --mode novel v2: 정서 극성 폭 · 주제 전환 유형 · 문장 첫머리
퇴고 1회 상한·의미표지 8종 diff·과잉 편집 30% 가드는 `verify_gates.py`에 있다.

종료 코드: 0 = error 없음(또는 --strict 미지정), 1 = --strict + error, 2 = 입력 오류.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import slop_lint_v1 as base  # noqa: E402  (vendored masking/paragraph helpers)
import flattening_signals as humanize  # noqa: E402  (v1.1.0 humanize additions)

VERSION = "1.2.1"
DEFAULT_RULES = HERE / "rules_kr_en.json"
SUPPORTED_SUFFIXES = (".md", ".markdown", ".tex", ".txt")

_RX_CACHE: dict[str, re.Pattern[str]] = {}


def _rx(pattern: str, multiline: bool = True, ignorecase: bool = False) -> re.Pattern[str]:
    flags = (re.MULTILINE if multiline else 0) | (re.IGNORECASE if ignorecase else 0)
    key = f"{flags}:{pattern}"
    if key not in _RX_CACHE:
        _RX_CACHE[key] = re.compile(pattern, flags)
    return _RX_CACHE[key]


# ---------------------------------------------------------------------------
# rule loading / mode resolution
# ---------------------------------------------------------------------------
def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_RULES
    data = json.loads(p.read_text(encoding="utf-8"))
    if "thresholds" not in data or "modes" not in data:
        raise ValueError(f"rules 파일 형식이 잘못되었습니다: {p}")
    return data


class ModeContext:
    def __init__(self, rules: dict[str, Any], mode: str):
        if mode not in rules.get("modes", {}):
            raise ValueError(f"알 수 없는 모드: {mode}")
        self.mode = mode
        self.rules = rules
        cfg = rules["modes"][mode]
        self.thr: dict[str, Any] = dict(rules["thresholds"])
        self.thr.update(cfg.get("threshold_overrides", {}))
        self.disabled: set[str] = set(cfg.get("disabled", []))
        self.severity_overrides: dict[str, str] = dict(cfg.get("severity_overrides", {}))
        self.narration_only = bool(cfg.get("narration_only_flatness", False))
        self.exempt_groups: set[str] = set(cfg.get("exempt_dialogue_groups", []))
        self.narrative_flattening = bool(cfg.get("narrative_flattening", False))
        self.cfg = cfg

    def enabled(self, group: str) -> bool:
        return group not in self.disabled

    def severity(self, group: str, default: str = "error") -> str:
        return self.severity_overrides.get(group, default)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _finding(rule: str, group: str, severity: str, priority: int, message: str,
             fix: str, *, line: int | None = None, quote: str = "",
             detail: dict[str, Any] | None = None, category: str | None = None) -> dict[str, Any]:
    f: dict[str, Any] = {
        "gate": "slop_gate",
        "rule": rule,
        "group": group,
        "category": category or group,
        "severity": severity,
        "priority": priority,
        "line": line,
        "quote": quote,
        "message": message,
        "fix": fix,
    }
    if detail:
        f["detail"] = detail
    return f


def _shorten(s: str, width: int = 72) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= width else s[: width - 1] + "…"


def _is_dialogue_para(p: base.Paragraph) -> bool:
    s = p.orig_flat.lstrip()
    if not s:
        return False
    return s[0] in "\"“'‘「『『—–" or s.startswith("- ")


def _mask_headings(masked: str) -> str:
    """Blank Markdown ATX / LaTeX section heading lines (position-preserving) for body-only density rules."""
    def _blank(m: re.Match[str]) -> str:
        return " " * len(m.group(0))

    out = re.sub(r"(?m)^[ \t]{0,3}#{1,6}[ \t].*$", _blank, masked)
    return re.sub(r"(?m)^[ \t]*\\(?:sub)*section\*?\{.*$", _blank, out)


def _sentence_line(lines: list[str], p: base.Paragraph, offset: int) -> int:
    """Map a character offset inside p.orig_flat (newlines flattened to spaces) to 1-based line."""
    acc = 0
    i = p.line - 1
    while i < len(lines):
        if i >= len(lines):
            break
        ln = len(lines[i])
        if offset <= acc + ln:
            return i + 1
        acc += ln + 1
        i += 1
        if i < len(lines) and lines[i].strip() == "":
            break
    return p.line


def _para_line_numbers(lines: list[str], p: base.Paragraph) -> list[int]:
    out = [p.line]
    i = p.line  # 0-based index of the line after the paragraph's first line
    while i < len(lines) and lines[i].strip() != "":
        out.append(i + 1)
        i += 1
    return out


def _sort_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def key(f: dict[str, Any]):
        sev = 0 if f.get("severity") == "error" else 1
        line = f.get("line") if f.get("line") is not None else 10**9
        return (sev, f.get("priority", 50), line, f.get("rule", ""))
    return sorted(findings, key=key)


def _pick_targets(findings: list[dict[str, Any]], n: int = 3) -> list[dict[str, Any]]:
    errs = [f for f in _sort_findings(findings) if f.get("severity") == "error"]
    return errs[:n]


# ---------------------------------------------------------------------------
# core lint
# ---------------------------------------------------------------------------
def lint_text(text: str, mode: str = "paper", rules: dict[str, Any] | None = None,
              source: str = "<memory>", suffix: str = ".md",
              allow_terms: list[str] | None = None) -> dict[str, Any]:
    rules = rules or load_rules()
    ctx = ModeContext(rules, mode)
    suffix = suffix.lower()
    if suffix == ".markdown":
        suffix = ".md"
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"지원하지 않는 확장자: {suffix}")

    allow = set()
    for item in (allow_terms or []):
        for part in str(item).split(","):
            part = part.strip().lower()
            if part:
                allow.add(part)

    masked = base.mask_text(text, suffix)
    if len(masked) != len(text):
        masked = (masked + " " * len(text))[: len(text)]
    # v1.2.1: quote-stripped view for skip_quotes terms and quote-free density rules.
    masked_nq = humanize.strip_quoted(masked)

    language = base.detect_language(masked)
    if suffix == ".tex":
        paragraphs, sections, _ = base.extract_paragraphs(text, masked, suffix)
    else:
        # vendored extract_paragraphs는 level-1 제목(#) 뒤의 짧은 첫 문단을 부제로 오인해
        # 건너뛴다. 더미 level-2 제목 한 줄을 앞에 붙여 body_started를 켜고 줄 번호를 되돌린다.
        prefix = "## _\n"
        paragraphs, sections, _ = base.extract_paragraphs(prefix + text, prefix + masked, suffix)
        for p in paragraphs:
            p.line -= 1
        sections = [dict(sec, line=sec.get("line", 2) - 1) for sec in sections[1:]]
    lines = text.split("\n")
    all_words = base.count_words(masked)
    total_sentences = sum(len(p.sentences) for p in paragraphs)
    words_per_1000 = (1000.0 / all_words) if all_words else 0.0

    dialogue_lines: set[int] = set()
    for p in paragraphs:
        if _is_dialogue_para(p):
            dialogue_lines.update(_para_line_numbers(lines, p))

    findings: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}

    # ---------------- term rules (JSON-driven: clichés, forecast, workspace, email) ----
    term_hits: list[dict[str, Any]] = []
    for section_key in ("terms_ko", "terms_en"):
        for term in rules.get(section_key, []):
            modes = term.get("modes")
            if modes and mode not in modes:
                continue
            group = term.get("group", "ko_ai_cliche")
            if not ctx.enabled(group):
                continue
            # 작업장 용어 누출은 한국어 원고용 규칙이다. 영문 기술 보고서에서는
            # gate·receipt·ledger·PASS/FAIL·HOLD 같은 영단어가 정상 기술 용어이므로
            # 영문 문서(language == "en")에서는 이 그룹을 건너뛴다(헤더·본문 공통).
            if group == "workspace_terms" and language == "en":
                continue
            key = term["key"]
            label = term.get("label", key)
            if any(x in allow for x in (key.lower(), label.lower().strip("'\""))):
                continue
            rx = _rx(term["pattern"], ignorecase=(term.get("lang") == "en"))
            hay = masked_nq if term.get("skip_quotes") else masked
            matches = list(rx.finditer(hay))
            if group in ctx.exempt_groups and dialogue_lines:
                matches = [m for m in matches
                           if base.offset_to_line(hay, (m.span(1) if m.lastindex else m.span())[0])
                           not in dialogue_lines]
            if not matches:
                continue
            # v1.2.1 anchor ①: in paper mode these terms warn only on a dense paragraph (>= N hits),
            # not on the word-density cap (counter-evidence: human prose uses them more often).
            para_density = term.get("paper_para_density")
            if mode == "paper" and para_density:
                dense: list[tuple[base.Paragraph, int, str]] = []
                for p in paragraphs:
                    nq_flat = humanize.strip_quoted(p.mask_flat)
                    pms = list(rx.finditer(nq_flat))
                    if len(pms) >= int(para_density):
                        dense.append((p, len(pms), p.orig_flat[pms[0].start():pms[0].end()].strip()))
                if dense:
                    p0, cnt0, q0 = dense[0]
                    findings.append(_finding(
                        key, group, "warn", int(term.get("priority", 50)),
                        f"{label} 문단 밀집 {cnt0}회 (기준 {int(para_density)}회+) — {group}",
                        term.get("fix", ""), line=p0.line, quote=_shorten(q0, 64),
                        detail={"paragraph": p0.index, "count": cnt0,
                                "paragraph_density": int(para_density),
                                "rationale": term.get("rationale", ""),
                                "sources": term.get("sources", [])},
                        category=group))
                term_hits.append({"key": key, "label": label, "count": len(matches),
                                  "cap": 0, "exceeded": bool(dense), "lines": []})
                continue
            free = int(term.get("free", 0))
            per_words = int(term.get("per_words", 0))
            cap = free + (int(all_words / per_words) if per_words > 0 else 0)
            if len(matches) <= cap:
                if term.get("group") == "workspace_terms":
                    term_hits.append({"key": key, "label": label, "count": len(matches),
                                      "cap": cap, "exceeded": False, "lines": []})
                continue

            sev_by_mode = term.get("severity_by_mode", {})
            severity = sev_by_mode.get(mode, ctx.severity(group, term.get("severity", "error")))
            priority = int(term.get("priority", 50))
            lines_hit: list[int] = []
            quotes: list[str] = []
            for m in matches:
                span = m.span(1) if m.lastindex else m.span()
                line_no = base.offset_to_line(masked, span[0])
                quote = text[span[0]:span[1]].strip() or text[span[0]:span[1]]
                lines_hit.append(line_no)
                quotes.append(quote)
                if per_words > 0 or free > 0:
                    msg = f"{label} {len(matches)}회 (허용 {cap}회) — 밀도 초과"
                else:
                    msg = f"{label} 금지어 {len(matches)}회"
                findings.append(_finding(
                    key, group, severity, priority, msg, term.get("fix", ""),
                    line=line_no, quote=quote,
                    detail={"count": len(matches), "cap": cap,
                            "rationale": term.get("rationale", ""), "lang": term.get("lang")},
                    category=group,
                ))
            term_hits.append({"key": key, "label": label, "count": len(matches),
                              "cap": cap, "exceeded": True, "lines": lines_hit,
                              "quotes": quotes[:6]})
    metrics["term_hits"] = term_hits

    # ---------------- contrastive: "A가 아니라 B다" / "not X but Y" -----------------
    if ctx.enabled("ko_contrastive"):
        rx_ko = [_rx(p) for p in rules.get("contrastive_ko", [])]
        rx_en = [_rx(p, ignorecase=True) for p in rules.get("contrastive_en", [])]
        neutrals = [s.replace(" ", "") for s in rules.get("contrastive_neutral_ko", [])]
        total_con = 0
        paragraphs_with: list[dict[str, Any]] = []
        for p in paragraphs:
            if "ko_contrastive" in ctx.exempt_groups and _is_dialogue_para(p):
                continue
            hits: list[dict[str, Any]] = []
            for s in p.sentences:
                seg = s["masked"]
                spans: list[tuple[int, int]] = []
                for rx in rx_ko:
                    for m in rx.finditer(seg):
                        a, b = m.span()
                        window = seg[max(0, a - 6): b + 3].replace(" ", "")
                        if any(n and n in window for n in neutrals):
                            continue
                        spans.append((a, b))
                for rx in rx_en:
                    for m in rx.finditer(seg):
                        a, b = m.span()
                        spans.append((a, b))
                if not spans:
                    continue
                spans.sort()
                merged: list[tuple[int, int]] = []
                for a, b in spans:
                    if merged and a < merged[-1][1]:
                        merged[-1] = (merged[-1][0], max(merged[-1][1], b))
                    else:
                        merged.append((a, b))
                for a, b in merged:
                    quote = s["display"][max(0, a - 12): b + 12].strip() or s["display"]
                    hits.append({
                        "line": _sentence_line(lines, p, s["start"]),
                        "quote": _shorten(quote, 80),
                        "sentence": s["display"],
                    })
            if hits:
                total_con += len(hits)
                paragraphs_with.append({"paragraph": p.index, "line": p.line, "count": len(hits),
                                        "hits": hits})
                if len(hits) > int(ctx.thr["contrastive_per_paragraph_fail"]):
                    h0 = hits[0]
                    findings.append(_finding(
                        "contrastive_para", "ko_contrastive",
                        ctx.severity("ko_contrastive"), 20,
                        f"문단 {p.index}에 'A가 아니라 B다/not X but Y' {len(hits)}회 (허용 1회)",
                        rules.get("fix_contrastive", "대조 구문은 문단당 1개까지만 두고, 나머지는 직접 서술하세요."),
                        line=h0["line"], quote=h0["quote"],
                        detail={"paragraph": p.index, "excerpts": [h["quote"] for h in hits[:4]]},
                    ))
        n_para = max(1, len(paragraphs))
        per_para = total_con / n_para
        per_1000 = total_con * words_per_1000
        metrics["contrastive"] = {
            "total": total_con, "per_paragraph_avg": round(per_para, 3),
            "per_1000_words": round(per_1000, 2), "paragraphs_over_1": [
                e["paragraph"] for e in paragraphs_with if e["count"] > 1],
        }
        if total_con >= 2 and (
                per_para > float(ctx.thr["contrastive_global_fail_per_para"])
                or per_1000 > float(ctx.thr["contrastive_global_fail_per_1000w"])):
            findings.append(_finding(
                "contrastive_global", "ko_contrastive", ctx.severity("ko_contrastive"), 20,
                f"'A가 아니라 B다' 전체 과다: {total_con}회 (문단당 {per_para:.2f}, 1000어당 {per_1000:.1f})",
                "대조 구문은 문단당 1개까지만 두고, 나머지는 직접 서술하세요.",
                quote=f"{total_con}회",
                detail=metrics["contrastive"],
            ))
        elif total_con >= 2 and (
                per_para > float(ctx.thr["contrastive_global_warn_per_para"])
                or per_1000 > float(ctx.thr["contrastive_global_warn_per_1000w"])):
            findings.append(_finding(
                "contrastive_global", "ko_contrastive", "warn", 21,
                f"'A가 아니라 B다' 전체 경보: {total_con}회 (문단당 {per_para:.2f}, 1000어당 {per_1000:.1f})",
                "대조 구문은 문단당 1개까지만 두고, 나머지는 직접 서술하세요.",
                quote=f"{total_con}회", detail=metrics["contrastive"],
            ))

    # ---------------- hedge density -----------------------------------------------
    if ctx.enabled("hedge") and total_sentences >= 3:
        rx_hko = _rx(rules["hedge_ko"])
        rx_hen = _rx(rules["hedge_en"], ignorecase=True)
        hedge_count = 0
        hedge_sentences = 0
        first_hit: tuple[int, str] | None = None
        for p in paragraphs:
            for s in p.sentences:
                c = len(rx_hko.findall(s["masked"])) + len(rx_hen.findall(s["masked"]))
                if c:
                    hedge_sentences += 1
                    hedge_count += c
                    if first_hit is None:
                        first_hit = (_sentence_line(lines, p, s["start"]), s["display"])
        ratio = hedge_count / total_sentences
        metrics["hedge"] = {"count": hedge_count, "sentences": total_sentences,
                            "ratio": round(ratio, 4)}
        g_sev = ctx.severity("hedge", "error")
        if ratio > float(ctx.thr["hedge_fail"]):
            findings.append(_finding(
                "hedge", "hedge", g_sev, 60,
                f"헤지 밀도 과다: {hedge_count}/{total_sentences}문장 = {ratio:.1%} (기준 ≤{float(ctx.thr['hedge_warn']):.0%})",
                "정말 불확실한 곳만 헤지하고, 나머지는 단정적으로 쓰세요.",
                line=first_hit[0] if first_hit else None,
                quote=_shorten(first_hit[1], 72) if first_hit else "",
                detail=metrics["hedge"]))
        elif ratio > float(ctx.thr["hedge_warn"]):
            findings.append(_finding(
                "hedge", "hedge", "warn", 61,
                f"헤지 밀도 주의: {hedge_count}/{total_sentences}문장 = {ratio:.1%} (기준 ≤{float(ctx.thr['hedge_warn']):.0%})",
                "정말 불확실한 곳만 헤지하고, 나머지는 단정적으로 쓰세요.",
                line=first_hit[0] if first_hit else None,
                quote=_shorten(first_hit[1], 72) if first_hit else "",
                detail=metrics["hedge"]))

    # ---------------- flatness: sentence CV / short runs / paragraph uniformity -----
    if ctx.enabled("ko_flatness"):
        rel_paras = [p for p in paragraphs if not (ctx.narration_only and _is_dialogue_para(p))]
        sent_items: list[tuple[base.Paragraph, dict[str, Any]]] = [
            (p, s) for p in rel_paras for s in p.sentences]
        sent_lengths = [len(base.tokens(s["masked"])) for _, s in sent_items]
        sent_lengths_nz = [x for x in sent_lengths if x > 0]
        para_word_lengths = [base.count_words(p.mask_flat) for p in rel_paras]
        g_sev = ctx.severity("ko_flatness", "error")
        flat_metrics: dict[str, Any] = {}

        if len(sent_lengths_nz) >= int(ctx.thr["min_sentences_for_burstiness"]):
            mean = statistics.mean(sent_lengths_nz)
            sd = statistics.pstdev(sent_lengths_nz) if len(sent_lengths_nz) >= 2 else 0.0
            cv = (sd / mean) if mean else 0.0
            flat_metrics["sentence_length"] = {"mean": round(mean, 2), "sd": round(sd, 2),
                                               "cv": round(cv, 3), "n": len(sent_lengths_nz),
                                               "min": min(sent_lengths_nz), "max": max(sent_lengths_nz)}
            if cv < float(ctx.thr["sentence_cv_fail"]):
                findings.append(_finding(
                    "flat_cv", "ko_flatness", g_sev, 40,
                    f"문장 길이 평탄(CV {cv:.2f} < {float(ctx.thr['sentence_cv_fail']):.2f}); 평균 {mean:.1f}어절, SD {sd:.1f}",
                    "문장 길이를 기계적으로 균일하게 맞추지 말고, 핵심은 짧게 설명은 길게 변주하세요.",
                    quote=f"CV {cv:.2f}", detail=flat_metrics["sentence_length"]))
            elif cv < float(ctx.thr["sentence_cv_warn"]):
                findings.append(_finding(
                    "flat_cv", "ko_flatness", "warn", 41,
                    f"문장 길이 편차 작음(CV {cv:.2f} < {float(ctx.thr['sentence_cv_warn']):.2f}); 평균 {mean:.1f}어절, SD {sd:.1f}",
                    "문장 길이를 기계적으로 균일하게 맞추지 말고, 핵심은 짧게 설명은 길게 변주하세요.",
                    quote=f"CV {cv:.2f}", detail=flat_metrics["sentence_length"]))

        # short-sentence runs inside each paragraph
        max_tok = int(ctx.thr["short_sentence_max_tokens"])
        best = {"run": 0, "line": None, "quote": "", "para": 0}
        short_total = 0
        rel_sentence_count = len(sent_items)
        for p in rel_paras:
            run = 0
            run_start: dict[str, Any] | None = None
            for s in p.sentences:
                w = len(base.tokens(s["masked"]))
                if 0 < w <= max_tok:
                    short_total += 1
                    if run == 0:
                        run_start = s
                    run += 1
                    if run > best["run"] and run_start is not None:
                        best = {"run": run, "para": p.index,
                                "line": _sentence_line(lines, p, run_start["start"]),
                                "quote": run_start["display"]}
                else:
                    run = 0
                    run_start = None
        short_share = (short_total / rel_sentence_count) if rel_sentence_count else 0.0
        flat_metrics["short_sentences"] = {"max_tokens": max_tok, "count": short_total,
                                           "total": rel_sentence_count,
                                           "share": round(short_share, 3),
                                           "longest_run": best["run"]}
        if best["run"] >= int(ctx.thr["short_run_fail"]):
            findings.append(_finding(
                "flat_short_run", "ko_flatness", g_sev, 40,
                f"단문 {best['run']}문장 연속(≤{max_tok}어절)",
                "단문을 잘게 끊지 말고, 이어지는 내용은 한 문단 안에서 충분히 풀어 쓰세요.",
                line=best["line"], quote=_shorten(best["quote"], 72),
                detail=flat_metrics["short_sentences"]))
        elif best["run"] >= int(ctx.thr["short_run_warn"]):
            findings.append(_finding(
                "flat_short_run", "ko_flatness", "warn", 41,
                f"단문 {best['run']}문장 연속(≤{max_tok}어절)",
                "단문을 잘게 끊지 말고, 이어지는 내용은 한 문단 안에서 충분히 풀어 쓰세요.",
                line=best["line"], quote=_shorten(best["quote"], 72),
                detail=flat_metrics["short_sentences"]))
        if rel_sentence_count >= int(ctx.thr["min_sentences_for_burstiness"]) and \
                short_share >= float(ctx.thr["short_share_fail"]):
            findings.append(_finding(
                "flat_short_share", "ko_flatness", g_sev, 40,
                f"짧은 문장 비율 {short_share:.0%} ({short_total}/{rel_sentence_count}, ≤{max_tok}어절)",
                "단문을 잘게 끊지 말고, 이어지는 내용은 한 문단 안에서 충분히 풀어 쓰세요.",
                quote=f"{short_share:.0%}", detail=flat_metrics["short_sentences"]))

        if len(para_word_lengths) >= int(ctx.thr["min_paragraphs_for_flatness"]):
            band = float(ctx.thr["similar_paragraph_band"])
            runs: list[list[int]] = []
            cur: list[int] = []
            for i, wl in enumerate(para_word_lengths):
                if cur:
                    ref = statistics.mean(para_word_lengths[j] for j in cur)
                    if ref > 0 and abs(wl - ref) / ref <= band:
                        cur.append(i)
                    else:
                        if len(cur) >= 2:
                            runs.append(cur)
                        cur = [i]
                else:
                    cur = [i]
            if len(cur) >= 2:
                runs.append(cur)
            longest = max(runs, key=len) if runs else []
            mean_p = statistics.mean(para_word_lengths)
            sd_p = statistics.pstdev(para_word_lengths) if len(para_word_lengths) >= 2 else 0.0
            cv_p = (sd_p / mean_p) if mean_p else 0.0
            flat_metrics["paragraph_length"] = {
                "mean": round(mean_p, 1), "sd": round(sd_p, 1), "cv": round(cv_p, 3),
                "n": len(para_word_lengths),
                "longest_similar_run": len(longest),
                "run_paragraphs": [i + 1 for i in longest],
            }
            if len(longest) >= int(ctx.thr["similar_run_fail"]):
                first_p = rel_paras[longest[0]]
                findings.append(_finding(
                    "flat_para_run", "ko_flatness", g_sev, 40,
                    f"연속 비슷한 길이 문단 {len(longest)}개 (문단 {', '.join(str(i + 1) for i in longest)}; 문단 길이 CV {cv_p:.2f})",
                    "문단 길이를 고르게 맞추지 말고, 주장·근거·해석의 분량을 내용에 맞추세요.",
                    line=first_p.line, quote=_shorten(first_p.sentences[0]["display"], 72),
                    detail=flat_metrics["paragraph_length"]))
            elif len(longest) >= int(ctx.thr["similar_run_warn"]):
                first_p = rel_paras[longest[0]]
                findings.append(_finding(
                    "flat_para_run", "ko_flatness", "warn", 41,
                    f"연속 비슷한 길이 문단 {len(longest)}개 (문단 {', '.join(str(i + 1) for i in longest)})",
                    "문단 길이를 고르게 맞추지 말고, 주장·근거·해석의 분량을 내용에 맞추세요.",
                    line=first_p.line, quote=_shorten(first_p.sentences[0]["display"], 72),
                    detail=flat_metrics["paragraph_length"]))
            if cv_p < float(ctx.thr["paragraph_cv_warn"]):
                findings.append(_finding(
                    "flat_para_cv", "ko_flatness", "warn", 41,
                    f"문단 길이 CV 낮음({cv_p:.2f}): 문단 길이가 모두 비슷함",
                    "문단 길이를 고르게 맞추지 말고, 주장·근거·해석의 분량을 내용에 맞추세요.",
                    quote=f"CV {cv_p:.2f}", detail=flat_metrics["paragraph_length"]))

        # v1.1.0 humanize additions (T-02): closing-function run / connective gap / lexical ticks.
        # Korean-only and warn-only; the list is evidence for a human reader, never a quality verdict.
        if language != "en":
            hz = humanize.humanize_flatness(
                rel_paras, sent_items, rules, ctx.thr, all_words,
                lambda p, s: _sentence_line(lines, p, s["start"]))
            flat_metrics["closing_functions"] = hz["closure"]
            flat_metrics["connective_gap"] = hz["connectives"]
            flat_metrics["lexical_ticks"] = hz["lexical_ticks"]
            for hf in hz["findings"]:
                detail = dict(hf.get("detail") or {})
                for k in ("function", "run", "paragraphs", "connective", "label", "word"):
                    val = hf.get(k)
                    if val is not None:
                        detail.setdefault(k, val)
                findings.append(_finding(
                    hf["rule"], "ko_flatness", hf["severity"], hf["priority"],
                    hf["message"], hf["fix"], line=hf.get("line"),
                    quote=hf.get("quote", ""), detail=detail or None))
        metrics["flatness"] = flat_metrics

    # ---------------- v1.2.1 ATLAS §5–§6 rules (warn anchors + shorts/novel profiles) ---
    v121_cfg = rules.get("v121_rules", {})
    v121_metrics: dict[str, Any] = {}
    if v121_cfg:
        sent_items = [(p, s) for p in paragraphs for s in p.sentences]
        sent_nq: list[tuple[base.Paragraph, dict[str, Any], str]] = []
        for p in paragraphs:
            nq_flat = humanize.strip_quoted(p.mask_flat)
            for s in p.sentences:
                sent_nq.append((p, s, nq_flat[s["start"]:s["end"]]))
        body_mask = _mask_headings(masked_nq)

        def _v121_on(cfg: dict[str, Any]) -> bool:
            modes = cfg.get("modes")
            return (not modes) or (mode in modes)

        def _v121_lang(cfg: dict[str, Any]) -> bool:
            req = cfg.get("language")
            if req == "ko":
                return language != "en"
            if req == "en":
                return language == "en"
            return True

        def _line_of(p: base.Paragraph, s: dict[str, Any]) -> int:
            return _sentence_line(lines, p, s["start"])

        def _add_v121(found: list[dict[str, Any]]) -> None:
            for hf in found:
                findings.append(_finding(
                    hf["rule"], hf.get("group", "v121"), hf.get("severity", "warn"),
                    int(hf.get("priority", 44)), hf["message"], hf["fix"],
                    line=hf.get("line"), quote=hf.get("quote", ""),
                    detail=hf.get("detail"), category=hf.get("group", "v121")))

        _c = v121_cfg.get("ko_em_dash_density", {})
        if _c and _v121_on(_c) and _v121_lang(_c):
            m, fnd = humanize.em_dash_density(body_mask, text, _c)
            v121_metrics["ko_em_dash_density"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("ko_long_sentence_deficit", {})
        if _c and _v121_on(_c) and _v121_lang(_c):
            m, fnd = humanize.long_sentence_deficit(sent_items, _c)
            v121_metrics["ko_long_sentence_deficit"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("ko_comma_density", {})
        if _c and _v121_on(_c) and _v121_lang(_c):
            m, fnd = humanize.comma_density(masked_nq, sent_nq, text, _c)
            v121_metrics["ko_comma_density"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("ko_discourse_opener_tick", {})
        if _c and _v121_on(_c) and _v121_lang(_c):
            m, fnd = humanize.discourse_opener_ticks(sent_nq, _c, _line_of)
            v121_metrics["ko_discourse_opener_tick"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("ko_paper_excess_verb", {})
        if _c and _v121_on(_c) and _v121_lang(_c):
            m, fnd = humanize.paper_excess_verbs(text, masked_nq, _c)
            v121_metrics["ko_paper_excess_verb"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("en_slop_phrase", {})
        if _c and _v121_on(_c) and _v121_lang(_c):
            m, fnd = humanize.en_slop_phrases(text, masked_nq, all_words, _c)
            v121_metrics["en_slop_phrase"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("en_contrastive_struct", {})
        if _c and _v121_on(_c):
            m, fnd = humanize.en_contrastive_struct(text, masked_nq, _c)
            v121_metrics["en_contrastive_struct"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("shorts_same_ending_run", {})
        if _c and _v121_on(_c) and _v121_lang(_c):
            m, fnd = humanize.shorts_same_ending_run(sent_items, _c, _line_of)
            v121_metrics["shorts_same_ending_run"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("shorts_spoken_mix", {})
        if _c and _v121_on(_c) and _v121_lang(_c):
            m, fnd = humanize.shorts_spoken_mix(sent_items, _c)
            v121_metrics["shorts_spoken_mix"] = m
            _add_v121(fnd)

        _c = v121_cfg.get("shorts_abbrev_spelling", {})
        if _c and _v121_on(_c):
            m, fnd = humanize.shorts_abbrev_spelling(text, masked, _c)
            v121_metrics["shorts_abbrev_spelling"] = m
            _add_v121(fnd)

        if ctx.narrative_flattening and language != "en":
            rel_paras = [p for p in paragraphs if not _is_dialogue_para(p)]
            nf = humanize.narrative_flattening(rel_paras, rules, ctx.thr, _line_of)
            v121_metrics["narrative_flattening"] = nf["metrics"]
            _add_v121(nf["findings"])

    if v121_metrics:
        metrics["v121"] = v121_metrics

    # ---------------- cut-last-sentence --------------------------------------------
    if ctx.enabled("cut_last_sentence"):
        rx_cl_ko = [(e["name"], _rx(e["pattern"])) for e in rules.get("cut_last_ko", [])]
        rx_cl_en = [(e["name"], _rx(e["pattern"], ignorecase=True)) for e in rules.get("cut_last_en", [])]
        flagged_total = 0
        para_considered = 0
        for p in paragraphs:
            if ctx.narration_only and _is_dialogue_para(p):
                continue
            if not p.sentences:
                continue
            para_considered += 1
            last = p.sentences[-1]
            disp = last["display"]
            matched: list[str] = []
            for name, rx in rx_cl_ko + rx_cl_en:
                if rx.search(disp) and name not in matched:
                    matched.append(name)
            if matched:
                flagged_total += 1
                findings.append(_finding(
                    "cut_last", "cut_last_sentence", "warn", 65,
                    f"문단 {p.index} 마지막 문장이 요약/격언/의의/단서 패턴({', '.join(matched)})",
                    "마지막 문장은 요약·격언·의의 선언 대신 구체적 사실이나 다음 행동으로 끝내세요.",
                    line=_sentence_line(lines, p, last["start"]),
                    quote=_shorten(disp, 72),
                    detail={"paragraph": p.index, "patterns": matched}))
        cut_ratio = (flagged_total / para_considered) if para_considered else 0.0
        metrics["cut_last_sentence"] = {"flagged": flagged_total, "paragraphs": para_considered,
                                        "ratio": round(cut_ratio, 3)}
        if para_considered:
            g_sev = ctx.severity("cut_last_sentence", "error")
            if cut_ratio > float(ctx.thr["cut_last_ratio_fail"]):
                findings.append(_finding(
                    "cut_last_ratio", "cut_last_sentence", g_sev, 64,
                    f"Cut-Last-Sentence 남발: 문단 {flagged_total}/{para_considered} ({cut_ratio:.0%}) 종결 패턴",
                    "마지막 문장은 요약·격언·의의 선언 대신 구체적 사실이나 다음 행동으로 끝내세요.",
                    quote=f"{cut_ratio:.0%}", detail=metrics["cut_last_sentence"]))
            elif cut_ratio > float(ctx.thr["cut_last_ratio_warn"]):
                findings.append(_finding(
                    "cut_last_ratio", "cut_last_sentence", "warn", 64,
                    f"Cut-Last-Sentence 주의: 문단 {flagged_total}/{para_considered} ({cut_ratio:.0%}) 종결 패턴",
                    "마지막 문장은 요약·격언·의의 선언 대신 구체적 사실이나 다음 행동으로 끝내세요.",
                    quote=f"{cut_ratio:.0%}", detail=metrics["cut_last_sentence"]))

    # ---------------- ~적 overuse -------------------------------------------------
    if ctx.enabled("ko_jeok"):
        jcfg = rules.get("jeok", {})
        rx_j = _rx(jcfg.get("pattern", r"(?<![가-힣])([가-힣]{2,}적)(?=(?:인|으로|이며|이다|이어|하게|으로서))"))
        wl = tuple(jcfg.get("whitelist_prefix", []))
        jm = [m for m in rx_j.finditer(masked)
              if not any(m.group(1).startswith(w) for w in wl)]
        cap = int(jcfg.get("free", 2)) + int(all_words / int(jcfg.get("per_words", 500)))
        ratio = (len(jm) / total_sentences) if total_sentences else 0.0
        exceeded = len(jm) > cap or ratio > float(jcfg.get("ratio_fail", 0.20))
        metrics["ko_jeok"] = {"count": len(jm), "cap": cap, "ratio": round(ratio, 3),
                              "exceeded": exceeded}
        if exceeded:
            g_sev = ctx.severity("ko_jeok", "error")
            for m in jm:
                span = m.span(1) if m.lastindex else m.span()
                line_no = base.offset_to_line(masked, span[0])
                findings.append(_finding(
                    "jeok", "ko_jeok", g_sev, 70,
                    f"~적 남발 {len(jm)}회 (허용 {cap}회, 문장 대비 {ratio:.1%})",
                    "'~적'을 '~하는 방식/특징' 같은 구체적 표현으로 풀어 쓰세요.",
                    line=line_no, quote=text[span[0]:span[1]],
                    detail=metrics["ko_jeok"]))

    # ---------------- ~할 수 있다 run ---------------------------------------------
    if ctx.enabled("su_can_run"):
        rx_su = _rx(rules["su_can"])
        flags: list[tuple[base.Paragraph, dict[str, Any], bool]] = []
        for p in paragraphs:
            if ctx.narration_only and _is_dialogue_para(p):
                continue
            for s in p.sentences:
                flags.append((p, s, bool(rx_su.search(s["masked"]))))
        run = 0
        best_run = 0
        best_first: tuple[base.Paragraph, dict[str, Any]] | None = None
        run_first: tuple[base.Paragraph, dict[str, Any]] | None = None
        total_su = 0
        for p, s, is_can in flags:
            if is_can:
                total_su += 1
                if run == 0:
                    run_first = (p, s)
                run += 1
                if run > best_run:
                    best_run = run
                    best_first = run_first
            else:
                run = 0
                run_first = None
        metrics["su_can_run"] = {"total": total_su, "longest_run": best_run}
        if best_run >= int(ctx.thr["su_can_run_fail"]):
            p0, s0 = best_first  # type: ignore[misc]
            findings.append(_finding(
                "su_can_run", "su_can_run", ctx.severity("su_can_run", "error"), 70,
                f"'~할 수 있다' {best_run}문장 연속 감지",
                "'~할 수 있다'를 단정 가능한 문장으로 바꾸세요.",
                line=_sentence_line(lines, p0, s0["start"]),
                quote=_shorten(s0["display"], 72), detail=metrics["su_can_run"]))
        elif best_run == int(ctx.thr["su_can_run_warn"]) and total_su >= 4:
            p0, s0 = best_first  # type: ignore[misc]
            findings.append(_finding(
                "su_can_run", "su_can_run", "warn", 71,
                f"'~할 수 있다' {best_run}문장 연속 (총 {total_su}문장)",
                "'~할 수 있다'를 단정 가능한 문장으로 바꾸세요.",
                line=_sentence_line(lines, p0, s0["start"]),
                quote=_shorten(s0["display"], 72), detail=metrics["su_can_run"]))

    # ---------------- anaphora stub (지시어로만 가리키는 끊김) ---------------------
    if ctx.enabled("ko_reference_break"):
        acfg = rules.get("anaphora", {})
        rx_subj = _rx(acfg.get("subject_pattern", r"^(?:이는|이것은|그것은)"), multiline=False)
        rx_pred = _rx(acfg.get("predicate_pattern", r"이다$"), multiline=False)
        max_tok = int(acfg.get("max_tokens", 16))
        g_sev = ctx.severity("ko_reference_break", "error")
        for p in paragraphs:
            if "ko_reference_break" in ctx.exempt_groups and _is_dialogue_para(p):
                continue
            prev_anaph = False
            for idx, s in enumerate(p.sentences):
                disp = s["display"].strip().strip("\"'“”‘’「」『』")
                is_anaph = bool(rx_subj.search(disp))
                if idx > 0 and is_anaph:
                    body = disp.rstrip(" .!?。！？")
                    w = len(base.tokens(s["masked"]))
                    if w <= max_tok and rx_pred.search(body):
                        findings.append(_finding(
                            "ref_anaphora_stub", "ko_reference_break", g_sev, 35,
                            f"앞 문장을 지시어로만 가리키는 짧은 문장({w}어절): 지시어를 지우고 앞 문장과 합치세요",
                            "앞 문장과 합쳐 지시어 없이 한 번에 설명하세요.",
                            line=_sentence_line(lines, p, s["start"]),
                            quote=_shorten(disp, 72),
                            detail={"paragraph": p.index, "tokens": w}))
                    elif prev_anaph:
                        findings.append(_finding(
                            "ref_anaphora_chain", "ko_reference_break", "warn", 36,
                            "지시어로 시작하는 문장이 연속됩니다",
                            "지시어로만 이어 붙이지 말고, 무엇을 가리키는지 명확히 쓰세요.",
                            line=_sentence_line(lines, p, s["start"]),
                            quote=_shorten(disp, 72)))
                prev_anaph = is_anaph

    # ---------------- conclusion buried (결론 선제시) ------------------------------
    if ctx.enabled("ko_conclusion_buried") and paragraphs:
        g_sev = ctx.severity("ko_conclusion_buried", "error")
        # 1) background-template opening (first sentence of the draft)
        first_p = paragraphs[0]
        if first_p.sentences:
            s0 = first_p.sentences[0]
            for entry in rules.get("intro_background", []):
                m = _rx(entry["pattern"], ignorecase=bool(entry.get("ignorecase"))).search(s0["display"].strip())
                if m:
                    findings.append(_finding(
                        "intro_background_open", "ko_conclusion_buried", g_sev, 12,
                        f"배경 상투어로 시작합니다({entry['name']}): 결론을 첫 문단에 먼저 제시하세요",
                        "배경 상투어를 지우고, 첫 문단에 결론·핵심 주장을 먼저 쓰세요.",
                        line=_sentence_line(lines, first_p, s0["start"]),
                        quote=_shorten(s0["display"], 72)))
                    break
        # 2) deferral phrases anywhere
        for entry in rules.get("deferral", []):
            rx = _rx(entry["pattern"], ignorecase=bool(entry.get("ignorecase")))
            for p in paragraphs:
                for s in p.sentences:
                    for m in rx.finditer(s["display"]):
                        findings.append(_finding(
                            "deferred_thesis", "ko_conclusion_buried", g_sev, 12,
                            f"결론·내용을 뒤로 미루는 문장({entry['name']})",
                            "뒤로 미루지 말고 그 자리에서 결론을 먼저 제시하세요.",
                            line=_sentence_line(lines, p, s["start"]),
                            quote=_shorten(m.group(0), 72)))
        # 3) conclusion marker only in last paragraph
        if len(paragraphs) >= 3:
            rx_cm = _rx(rules.get("conclusion_markers", r"결론적으로|따라서"), ignorecase=True)
            first_two = "\n".join(p.orig_flat for p in paragraphs[:2])
            last = paragraphs[-1]
            if not rx_cm.search(first_two):
                m = rx_cm.search(last.orig_flat)
                if m:
                    findings.append(_finding(
                        "thesis_buried_end", "ko_conclusion_buried", "warn", 13,
                        "결론 표지가 마지막 문단에만 있습니다: 핵심 결론을 첫 문단에 먼저 제시하세요",
                        "핵심 결론을 첫 문단에 먼저 제시하세요.",
                        line=last.line, quote=m.group(0)))

    # ---------------- assemble ----------------------------------------------------
    findings = _sort_findings(findings)
    errors = [f for f in findings if f["severity"] == "error"]
    warns = [f for f in findings if f["severity"] == "warn"]
    status = "FAIL" if errors else "PASS"

    report: dict[str, Any] = {
        "tool": "slop_gate.py",
        "version": VERSION,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": source,
        "suffix": suffix,
        "mode": mode,
        "language": language,
        "status": status,
        "error_count": len(errors),
        "warn_count": len(warns),
        "meta": {
            "chars": len(text),
            "words": all_words,
            "sentences": total_sentences,
            "paragraphs": len(paragraphs),
            "sections": len(sections),
        },
        "metrics": metrics,
        "findings": findings,
        "top_fix_targets": _pick_targets(findings, 3),
        "thresholds": ctx.thr,
    }
    return report


def lint_file(path: str | Path, mode: str = "paper", rules: dict[str, Any] | None = None,
              allow_terms: list[str] | None = None) -> dict[str, Any]:
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"파일을 찾을 수 없음: {p}")
    suffix = p.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"지원하지 않는 확장자: {p} (.md .tex .txt)")
    try:
        text = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = p.read_text(encoding="cp949", errors="replace")
    return lint_text(text, mode=mode, rules=rules, source=str(path), suffix=suffix,
                     allow_terms=allow_terms)


# ---------------------------------------------------------------------------
# formatting
# ---------------------------------------------------------------------------
def format_report(rep: dict[str, Any], *, max_findings: int | None = None,
                  show_warns: bool = True) -> str:
    m = rep["meta"]
    out: list[str] = []
    out.append(f"slop_gate v{rep['version']} · {rep['source']} · mode={rep['mode']} · lang={rep['language']}")
    out.append(
        f"{rep['status']} · errors={rep['error_count']} warnings={rep['warn_count']} · "
        f"chars={m['chars']} words={m['words']} sentences={m['sentences']} paragraphs={m['paragraphs']}")
    items = rep["findings"]
    if not show_warns:
        items = [f for f in items if f["severity"] == "error"]
    if max_findings is not None:
        items = items[:max_findings]
    if items:
        out.append("FINDINGS (line · rule · \"violation\" → fix):")
        for f in items:
            loc = f"L{f['line']}" if f.get("line") else "전체"
            tag = "ERR " if f["severity"] == "error" else "WARN"
            quote = _shorten(f.get("quote", ""), 64)
            out.append(f"  {tag} {loc:<5} [{f['rule']}] \"{quote}\" → {f['fix']}")
        if max_findings is not None and len(rep["findings"]) > max_findings:
            out.append(f"  … 나머지 {len(rep['findings']) - max_findings}건은 JSON 리포트 참고")
    else:
        out.append("위반 0 — 통과")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="slop_gate.py",
                                description="한·영 AI 슬롭 0토큰 하드 게이트 (paper|novel|email|shorts)")
    p.add_argument("files", nargs="+", help="검사할 .md/.tex/.txt 파일")
    p.add_argument("--mode", choices=["paper", "novel", "email", "shorts"], default="paper")
    p.add_argument("--rules", metavar="PATH", default=None, help="rules_kr_en.json 경로")
    p.add_argument("--strict", action="store_true", help="error가 있으면 exit 1")
    p.add_argument("--json", metavar="PATH", help="기계용 JSON 리포트 저장 ('-'면 stdout)")
    p.add_argument("--allow-terms", action="append", default=[], metavar="TERM[,TERM...]",
                   help="작업장 용어 허용 목록(쉼표 구분, 반복 가능)")
    p.add_argument("--max-findings", type=int, default=None, help="출력할 최대 발견 수")
    p.add_argument("--no-warns", action="store_true", help="터미널 출력에서 warn 숨김")
    p.add_argument("--quiet", action="store_true", help="터미널 요약 생략")
    p.add_argument("--version", action="version", version=f"slop_gate.py {VERSION}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        rules = load_rules(args.rules)
    except Exception as e:  # noqa: BLE001
        print(f"[slop_gate] 규칙 로드 실패: {e}", file=sys.stderr)
        return 2
    reports: list[dict[str, Any]] = []
    exit_code = 0
    for f in args.files:
        try:
            rep = lint_file(f, mode=args.mode, rules=rules, allow_terms=args.allow_terms)
        except Exception as e:  # noqa: BLE001
            print(f"[slop_gate] {e}", file=sys.stderr)
            return 2
        reports.append(rep)
        if not args.quiet:
            if args.json == "-":
                print(format_report(rep, max_findings=args.max_findings,
                                    show_warns=not args.no_warns), file=sys.stderr)
            else:
                print(format_report(rep, max_findings=args.max_findings,
                                    show_warns=not args.no_warns))
        if args.strict and rep["error_count"] > 0:
            exit_code = 1
    payload = {
        "tool": "slop_gate.py",
        "version": VERSION,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": args.mode,
        "files": reports,
    }
    if args.json and args.json != "-":
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
    elif args.json == "-":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
