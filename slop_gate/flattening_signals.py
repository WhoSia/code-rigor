#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""flattening_signals.py — slop_gate v1.1.0 humanize additions (T-02, stdlib only).

`ko_flatness`에 붙는 세 지표를 계산한다.
  1. 종결 기능 반복 — 문단 마지막 문장의 기능(한계·요약·행동·전이·해석·결과·질문)이
     연속으로 반복되는지 본다. 규칙 JSON의 closing_functions_ko 표지로 분류한다.
  2. 접속 표현 최소 간격 — 같은 접속 표현이 몇 문장 간격으로 반복되는지,
     문단 첫머리에 몇 번 나오는지 기록한다.
  3. 어휘 틱 — 문서 안에서 짧은 간격으로 되풀이되는 내용어를 찾는다.

세 지표는 모두 warn 전용이다. 판정은 사람이 하며, 이 모듈은 근거 목록만 남긴다.
한국어 전용이며, 영문 문서에는 호출하지 않는다.
"""
from __future__ import annotations

import re
from typing import Any, Callable

import slop_lint_v1 as base

CLOSING_RULES = "closing_functions_ko"

Finding = dict[str, Any]


def _clip(text: str, width: int = 48) -> str:
    s = re.sub(r"\s+", " ", text).strip()
    return s if len(s) <= width else s[: width - 1] + "…"


def closing_function(sentence: str, rules: dict[str, Any]) -> str:
    for entry in rules.get(CLOSING_RULES, []):
        if re.search(entry["pattern"], sentence):
            return str(entry["name"])
    return "UNCLASSIFIED"


def _closing_run(sequence: list[str]) -> tuple[int, int]:
    best, run, best_end = 0, 0, -1
    for i, fn in enumerate(sequence):
        run = run + 1 if fn != "UNCLASSIFIED" and i > 0 and fn == sequence[i - 1] else 1
        if fn != "UNCLASSIFIED" and run > best:
            best, best_end = run, i
    return best, best_end


def closing_function_metrics(rel_paras: list[base.Paragraph], rules: dict[str, Any],
                             thresholds: dict[str, Any],
                             line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> tuple[dict[str, Any], list[Finding]]:
    rows: list[dict[str, Any]] = []
    for p in rel_paras:
        if not p.sentences:
            continue
        last = p.sentences[-1]
        rows.append({"paragraph": p.index, "line": line_of(p, last),
                     "function": closing_function(last["display"], rules),
                     "quote": _clip(last["display"])})
    sequence = [r["function"] for r in rows]
    best, best_end = _closing_run(sequence)
    metrics: dict[str, Any] = {"sequence": sequence, "longest_identified_run": best}
    if best < int(thresholds.get("paragraph_end_run_warn", 3)):
        return metrics, []
    start = best_end - best + 1
    hit = rows[start]
    metrics["run_function"] = sequence[best_end]
    metrics["run_paragraphs"] = [rows[j]["paragraph"] for j in range(start, best_end + 1)]
    return metrics, [{"rule": "flat_closing_function", "severity": "warn", "priority": 42,
                      "function": sequence[best_end], "run": best, "line": hit["line"],
                      "quote": hit["quote"], "paragraphs": metrics["run_paragraphs"],
                      "message": (f"문단 {best}개 연속 같은 종결 기능({sequence[best_end]}) — "
                                  f"문단 {', '.join(str(i) for i in metrics['run_paragraphs'])}"),
                      "fix": "문단 끝을 같은 기능(한계·요약·행동)으로 반복하지 말고, 결과·해석·전이를 내용에 맞게 번갈아 닫으세요."}]


def _sentence_items(rel_paras: list[base.Paragraph],
                    line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> list[tuple[int, base.Paragraph, dict[str, Any], int]]:
    starts: list[int] = []
    acc = 0
    for p in rel_paras:
        starts.append(acc)
        acc += len(p.sentences)
    items: list[tuple[int, base.Paragraph, dict[str, Any], int]] = []
    for p, start in zip(rel_paras, starts):
        items.extend((start + li, p, s, li) for li, s in enumerate(p.sentences))
    return items


def _connective_occurrences(items: list[tuple[int, base.Paragraph, dict[str, Any], int]],
                            pattern: str, line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> list[dict[str, Any]]:
    occs: list[dict[str, Any]] = []
    for ordinal, p, s, local_i in items:
        disp = s["display"].strip()
        if re.search(pattern, disp):
            occs.append({"sentence": ordinal, "paragraph": p.index, "para_sentence": local_i,
                         "line": line_of(p, s), "quote": _clip(disp, 40)})
    return occs


def _connective_summary(occs: list[dict[str, Any]]) -> dict[str, Any]:
    gaps = [b["sentence"] - a["sentence"] - 1 for a, b in zip(occs, occs[1:])]
    pgaps = [b["paragraph"] - a["paragraph"] for a, b in zip(occs, occs[1:])]
    openings = sum(1 for o in occs if o["para_sentence"] == 0)
    return {"count": len(occs), "min_gap_sentences": min(gaps) if gaps else None,
            "min_gap_paragraphs": min(pgaps) if pgaps else None,
            "paragraph_openings": openings, "lines": [o["line"] for o in occs]}


def connective_metrics(rel_paras: list[base.Paragraph], rules: dict[str, Any],
                       thresholds: dict[str, Any],
                       line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> tuple[dict[str, Any], list[Finding]]:
    items = _sentence_items(rel_paras, line_of)
    min_count = int(thresholds.get("connective_min_count_warn", 3))
    max_gap = int(thresholds.get("connective_min_gap_sentences_warn", 1))
    open_warn = int(thresholds.get("connective_opening_count_warn", 3))
    metrics: dict[str, Any] = {}
    findings: list[Finding] = []
    for entry in rules.get("connectives_ko", []):
        occs = _connective_occurrences(items, entry["pattern"], line_of)
        if not occs:
            continue
        summary = _connective_summary(occs)
        metrics[entry["key"]] = summary
        gap_hit = summary["count"] >= min_count and summary["min_gap_sentences"] is not None \
            and summary["min_gap_sentences"] <= max_gap
        open_hit = summary["paragraph_openings"] >= open_warn
        if not (gap_hit or open_hit):
            continue
        reason = f"최소 간격 {summary['min_gap_sentences']}문장" if gap_hit else f"문단 첫머리 {summary['paragraph_openings']}회"
        findings.append({"rule": "flat_connective_gap", "severity": "warn", "priority": 42,
                         "connective": entry["key"], "label": entry.get("label", entry["key"]),
                         "line": occs[0]["line"], "quote": _clip(occs[0]["quote"]), "detail": summary,
                         "message": f"접속 표현 '{entry['key']}' 반복 {summary['count']}회 ({reason})",
                         "fix": "같은 접속 표현을 짧은 간격으로 반복하지 말고, 문맥상 필요한 곳만 남기세요."})
    return metrics, findings


def _content_word(word: str, particle_rx: re.Pattern[str], stop: set[str],
                  min_ko: int, min_en: int) -> str | None:
    w = word.lower()
    if re.fullmatch(r"[가-힣]+", w):
        stem = particle_rx.sub("", w) if len(w) > min_ko else w
        if len(stem) < min_ko:
            stem = w
        return stem if len(stem) >= min_ko and stem not in stop else None
    if re.fullmatch(r"[a-z]+", w):
        return w if len(w) >= min_en and w not in stop else None
    return None


def _sentence_content_words(masked: str, particle_rx: re.Pattern[str], stop: set[str],
                            min_ko: int, min_en: int) -> set[str]:
    words: set[str] = set()
    for w in base.tokens(masked):
        c = _content_word(w, particle_rx, stop, min_ko, min_en)
        if c:
            words.add(c)
    return words


def _window_max(idxs: list[int], n_sent: int, window: int) -> int:
    if n_sent < window or not idxs:
        return len(idxs)
    return max(sum(1 for x in idxs if start <= x < start + window)
               for start in range(0, n_sent - window + 1))


def _accumulate_words(seen: set[str], i: int, occ: dict[str, list[int]], counts: dict[str, int],
                      first: dict[str, tuple[base.Paragraph, dict[str, Any]]],
                      ps: tuple[base.Paragraph, dict[str, Any]]) -> None:
    for c in seen:
        occ.setdefault(c, []).append(i)
        first.setdefault(c, ps)
        counts[c] = counts.get(c, 0) + 1


def lexical_tick_metrics(sent_items: list[tuple[base.Paragraph, dict[str, Any]]], rules: dict[str, Any],
                         thresholds: dict[str, Any], all_words: int,
                         line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> tuple[dict[str, Any], list[Finding]]:
    cfg = rules.get("lexical_tick", {})
    stop = {str(w).lower() for w in cfg.get("stopwords", [])}
    particle_rx = re.compile(cfg.get("particle_pattern", r"(?!x)x"))
    min_ko = int(cfg.get("min_length_ko", 2))
    min_en = int(cfg.get("min_length_en", 4))
    counts: dict[str, int] = {}
    occ: dict[str, list[int]] = {}
    first: dict[str, tuple[base.Paragraph, dict[str, Any]]] = {}
    for i, (p, s) in enumerate(sent_items):
        seen = _sentence_content_words(s["masked"], particle_rx, stop, min_ko, min_en)
        _accumulate_words(seen, i, occ, counts, first, (p, s))
    min_count = int(thresholds.get("lexical_tick_min_count_warn", 4))
    window = int(thresholds.get("lexical_tick_window_size", 5))
    ticks: list[dict[str, Any]] = []
    for word, idxs in occ.items():
        if counts.get(word, 0) < min_count:
            continue
        adj = sum(1 for a, b in zip(idxs, idxs[1:]) if b == a + 1)
        wmax = _window_max(idxs, len(sent_items), window)
        per1000 = round(counts[word] * 1000.0 / all_words, 1) if all_words else 0.0
        ticks.append({"word": word, "count": counts[word], "adjacent_pairs": adj,
                      "max_in_window": wmax, "per_1000_words": per1000, "_first": first[word]})
    ticks.sort(key=lambda t: (-t["adjacent_pairs"], -t["max_in_window"], -t["count"], t["word"]))
    findings: list[Finding] = []
    adj_warn = int(thresholds.get("lexical_tick_adjacent_pairs_warn", 4))
    win_warn = int(thresholds.get("lexical_tick_window_max_warn", 4))
    density_warn = float(thresholds.get("lexical_tick_per_1000w_warn", 15.0))
    for t in ticks:
        if t["adjacent_pairs"] < adj_warn and t["max_in_window"] < win_warn:
            continue
        if t["per_1000_words"] < density_warn:
            continue
        p, s = t.pop("_first")
        findings.append({"rule": "flat_lexical_tick", "severity": "warn", "priority": 42,
                         "word": t["word"], "line": line_of(p, s), "quote": t["word"],
                         "detail": {k: v for k, v in t.items() if k != "_first"},
                         "message": (f"반복 내용어 '{t['word']}' {t['count']}회 "
                                     f"(인접 문장 쌍 {t['adjacent_pairs']}, {window}문장 창 최대 {t['max_in_window']}회)"),
                         "fix": "같은 내용어가 버릇처럼 반복되면 다른 표현으로 바꾸거나 문장을 다시 묶으세요."})
    top_n = int(thresholds.get("lexical_tick_top_n", 8))
    top = [{k: v for k, v in t.items() if k != "_first"} for t in ticks[:top_n]]
    return {"candidates": len(ticks), "top": top}, findings


def humanize_flatness(rel_paras: list[base.Paragraph], sent_items: list[tuple[base.Paragraph, dict[str, Any]]],
                      rules: dict[str, Any], thresholds: dict[str, Any], all_words: int,
                      line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> dict[str, Any]:
    """세 humanize 지표의 metrics와 warn findings를 돌려준다."""
    closing_m, closing_f = closing_function_metrics(rel_paras, rules, thresholds, line_of)
    conn_m, conn_f = connective_metrics(rel_paras, rules, thresholds, line_of)
    tick_m, tick_f = lexical_tick_metrics(sent_items, rules, thresholds, all_words, line_of)
    return {"closure": closing_m, "connectives": conn_m, "lexical_ticks": tick_m,
            "findings": closing_f + conn_f + tick_f}
