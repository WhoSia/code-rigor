#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# code-rigor: ignore-file G1_NESTED_SCAN — prose scan: linear passes over one document bounded by document length, not algorithmic input data.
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
import statistics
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


# ---------------------------------------------------------------------------
# v1.2.1 — ATLAS §5–§6 additions (deterministic, warn-first, no auto-fix)
#
# Every rule below is a frequency / distribution anchor, not an authorship
# verdict.  Clean-room: the statistics come from published papers and public
# reports (see `sources_registry.json` next to this file); no code was copied
# from the NOASSERTION/NONE repositories cited there.
# ---------------------------------------------------------------------------
_QUOTE_PATTERNS = (
    re.compile(r'"[^"\n]*"'),
    re.compile(r"“[^”\n]*”"),
    re.compile(r"‘[^’\n]*’"),
    re.compile(r"「[^」\n]*」"),
    re.compile(r"『[^』\n]*』"),
)


def strip_quoted(text: str) -> str:
    """Blank the inside of quoted spans, preserving length and newlines."""
    def _blank(m: re.Match[str]) -> str:
        s = m.group(0)
        if len(s) <= 2:
            return s
        return s[0] + "".join("\n" if ch == "\n" else " " for ch in s[1:-1]) + s[-1]

    out = text
    for rx in _QUOTE_PATTERNS:
        out = rx.sub(_blank, out)
    return out


def _v121(rule: str, group: str, message: str, fix: str, detail: dict[str, Any],
          *, line: int | None = None, quote: str = "", severity: str = "warn",
          priority: int = 44) -> Finding:
    return {"rule": rule, "group": group, "severity": severity, "priority": priority,
            "message": message, "fix": fix, "line": line, "quote": quote, "detail": detail}


def em_dash_density(body_mask: str, full_text: str, cfg: dict[str, Any]) -> tuple[dict[str, Any], list[Finding]]:
    """ko_em_dash_density — U+2014 density in the prose body (headings/tables/quotes/code blanked)."""
    thr = cfg.get("thresholds", {})
    dash = "\u2014"
    count = body_mask.count(dash)
    chars = len(re.sub(r"\s+", "", body_mask))
    min_chars = int(thr.get("min_chars", 500))
    warn_cpd = float(thr.get("chars_per_dash_warn", 500))
    fix_cpd = float(thr.get("chars_per_dash_fix", 300))
    cpd = (chars / count) if count else None
    metrics: dict[str, Any] = {"dashes": count, "body_chars": chars,
                               "chars_per_dash": round(cpd, 1) if cpd is not None else None}
    if chars < min_chars or count == 0 or cpd is None or cpd >= warn_cpd:
        return metrics, []
    band = "fix" if cpd < fix_cpd else "warn"
    pos = body_mask.find(dash)
    line = base.offset_to_line(full_text, pos)
    quote = full_text[max(0, pos - 18): pos + 18].replace("\n", " ").strip()
    detail = dict(metrics, band=band, threshold_chars_per_dash=int(warn_cpd))
    message = (f"본문 줄표(—) 밀도 {count}개 / {chars}자 = {cpd:.0f}자당 1개 "
               f"(사람 범위 ≥{int(warn_cpd)}자당 1개)")
    fix = "줄표(—)는 강조 부호로 남발하지 말고 쉼표·괄호 또는 두 문장으로 나누세요(자동 수정 없음)."
    return metrics, [_v121("ko_em_dash_density", "ko_density", message, fix, detail,
                           line=line, quote=_clip(quote, 64))]


def long_sentence_deficit(sent_items: list[tuple[base.Paragraph, dict[str, Any]]],
                          cfg: dict[str, Any]) -> tuple[dict[str, Any], list[Finding]]:
    """ko_long_sentence_deficit — share of sentences >= 100 non-space chars."""
    thr = cfg.get("thresholds", {})
    min_chars = int(thr.get("sentence_chars", 100))
    ratio_warn = float(thr.get("ratio_warn", 0.04))
    min_sent = int(thr.get("min_sentences", 5))
    total = len(sent_items)
    long_n = sum(1 for _, s in sent_items if len(re.sub(r"\s+", "", s["display"])) >= min_chars)
    ratio = long_n / total if total else 0.0
    metrics = {"sentences": total, "long_sentences": long_n, "ratio": round(ratio, 4),
               "threshold_chars": min_chars, "ratio_warn": ratio_warn}
    if total < min_sent or ratio >= ratio_warn:
        return metrics, []
    message = (f"100자 이상 긴 문장 {long_n}/{total} ({ratio:.1%} < {ratio_warn:.0%}) — 긴 문장 결핍")
    fix = "긴 호흡의 문장이 거의 없습니다 — 인접 문장을 이어 한 문장으로 만들되 내용을 새로 넣지 마세요."
    return metrics, [_v121("ko_long_sentence_deficit", "ko_density", message, fix, metrics)]


_NUM_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")


def comma_density(masked_nq: str, sent_nq: list[tuple[base.Paragraph, dict[str, Any], str]],
                  full_text: str, cfg: dict[str, Any]) -> tuple[dict[str, Any], list[Finding]]:
    """ko_comma_density — commas per 1,000 chars AND the comma-sentence share (number commas excluded)."""
    thr = cfg.get("thresholds", {})
    per_1k_warn = float(thr.get("commas_per_1k_warn", 42.0))
    sent_ratio_warn = float(thr.get("comma_sentence_ratio_warn", 0.36))
    min_sent = int(thr.get("min_sentences", 5))
    min_chars = int(thr.get("min_chars", 200))
    stripped = _NUM_COMMA_RE.sub("", masked_nq)
    comma_count = stripped.count(",")
    chars = len(re.sub(r"\s+", "", stripped))
    per_1k = (comma_count * 1000.0 / chars) if chars else 0.0
    total = len(sent_nq)
    comma_sents = sum(1 for _, _, seg in sent_nq if "," in _NUM_COMMA_RE.sub("", seg))
    ratio = (comma_sents / total) if total else 0.0
    metrics = {"commas": comma_count, "chars": chars, "commas_per_1k_chars": round(per_1k, 2),
               "comma_sentences": comma_sents, "sentences": total,
               "comma_sentence_ratio": round(ratio, 3)}
    if total < min_sent or chars < min_chars or per_1k < per_1k_warn or ratio < sent_ratio_warn:
        return metrics, []
    pos = masked_nq.find(",")
    line = base.offset_to_line(full_text, pos) if pos >= 0 else None
    quote = full_text[max(0, pos - 18): pos + 18].replace("\n", " ").strip() if pos >= 0 else ""
    message = (f"쉼표 밀도 {per_1k:.1f}/1k자 (기준 ≥{per_1k_warn:.0f}) · 쉼표 문장 "
               f"{ratio:.0%} (기준 ≥{sent_ratio_warn:.0%})")
    fix = "쉼표로 이어 붙인 긴 열거를 줄이고, 꼭 필요한 곳에만 쉼표를 쓰세요(인용·수치 쉼표 제외)."
    return metrics, [_v121("ko_comma_density", "ko_density", message, fix,
                           dict(metrics, commas_per_1k_warn=per_1k_warn,
                                comma_sentence_ratio_warn=sent_ratio_warn),
                           line=line, quote=_clip(quote, 64))]


def discourse_opener_ticks(sent_nq: list[tuple[base.Paragraph, dict[str, Any], str]],
                           cfg: dict[str, Any],
                           line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> tuple[dict[str, Any], list[Finding]]:
    """ko_discourse_opener_tick — per-document counts of five discourse ticks (>= threshold warns)."""
    metrics: dict[str, Any] = {}
    findings: list[Finding] = []
    for tick in cfg.get("ticks", []):
        rx = re.compile(tick["pattern"])
        hits: list[tuple[base.Paragraph, dict[str, Any]]] = []
        for p, s, seg in sent_nq:
            if rx.search(seg):
                hits.append((p, s))
        metrics[tick["key"]] = len(hits)
        limit = int(tick.get("threshold", 2))
        if len(hits) < limit:
            continue
        p0, s0 = hits[0]
        detail = {"tick": tick["key"], "count": len(hits), "threshold": limit,
                  "lines": [line_of(p, s) for p, s in hits[:8]]}
        message = f"{tick.get('label', tick['key'])} {len(hits)}회 (기준 <{limit})"
        findings.append(_v121("ko_discourse_opener_tick", "ko_discourse", message,
                              tick.get("fix", "같은 담화 표지를 반복하지 말고 문장을 다시 이으세요."),
                              detail, line=line_of(p0, s0), quote=_clip(s0["display"], 64)))
    return metrics, findings


def paper_excess_verbs(full_text: str, masked_nq: str, cfg: dict[str, Any]) -> tuple[dict[str, Any], list[Finding]]:
    """ko_paper_excess_verb — paper mode: 시사하* / 강조하* document counts (quotes excluded)."""
    metrics: dict[str, Any] = {}
    findings: list[Finding] = []
    for stem, limit in (cfg.get("verbs") or {}).items():
        # Korean conjugation drops the 하: 시사한다 = 시사+한다, 시사하는 = 시사하+는
        rx = re.compile(re.escape(stem[:-1]) + r"(?:하|한|했|해|할|함)[가-힣]*")
        ms = list(rx.finditer(masked_nq))
        metrics[stem] = len(ms)
        if len(ms) < int(limit):
            continue
        pos = ms[0].start()
        line = base.offset_to_line(full_text, pos)
        detail = {"stem": stem, "count": len(ms), "threshold": int(limit)}
        message = f"'{stem}*' {len(ms)}회 (기준 <{int(limit)}) — 논문 초록 과잉 동사"
        fix = "시사한다/강조한다 대신 무엇이 어떻게 달라졌는지 구체 동사로 쓰세요."
        findings.append(_v121("ko_paper_excess_verb", "ko_paper_verb", message, fix, detail,
                              line=line, quote=_clip(ms[0].group(0), 48)))
    return metrics, findings


def _phrase_regex(phrase: str) -> re.Pattern[str]:
    norm = phrase.lower().replace("’", "'").replace(",", " ")
    parts = [re.escape(part) for part in norm.split()]
    return re.compile(r"(?<![A-Za-z])" + r"\s+".join(parts) + r"(?![A-Za-z])", re.IGNORECASE)


def _word_regex(word: str) -> re.Pattern[str]:
    return re.compile(r"(?<![A-Za-z])" + re.escape(word.lower()) + r"(?![A-Za-z])", re.IGNORECASE)


def en_slop_phrases(full_text: str, masked_nq: str, all_words: int,
                    cfg: dict[str, Any]) -> tuple[dict[str, Any], list[Finding]]:
    """en_slop_phrase — Antislop top phrases + words per 1,000 English words (warn at >= 2)."""
    thr = cfg.get("thresholds", {})
    per_1k_warn = float(thr.get("per_1000_words_warn", 2.0))
    min_words = int(thr.get("min_words", 120))
    total = 0
    hits: list[dict[str, Any]] = []
    first: tuple[int, str] | None = None
    entries = [("phrase", p) for p in cfg.get("phrases", [])] + \
              [("word", w) for w in cfg.get("words", [])]
    for kind, pat in entries:
        rx = _phrase_regex(pat) if kind == "phrase" else _word_regex(pat)
        ms = list(rx.finditer(masked_nq))
        if not ms:
            continue
        total += len(ms)
        hits.append({"pattern": pat, "kind": kind, "count": len(ms)})
        if first is None or ms[0].start() < first[0]:
            first = (ms[0].start(), ms[0].group(0))
    density = (total * 1000.0 / all_words) if all_words else 0.0
    metrics = {"hits": total, "words": all_words, "per_1000_words": round(density, 2),
               "matches": sorted(hits, key=lambda h: (-h["count"], h["pattern"]))[:12]}
    if all_words < min_words or total == 0 or density < per_1k_warn or first is None:
        return metrics, []
    line = base.offset_to_line(full_text, first[0])
    detail = dict(metrics, threshold_per_1000_words=per_1k_warn)
    message = (f"영문 slop 어구·단어 {total}회 / {all_words}어 = "
               f"{density:.1f} per 1k words (기준 ≥{per_1k_warn:g})")
    fix = "Antislop 상위 어구·단어를 평문 동작과 구체적 감각으로 바꾸세요(비율 경고, 자동 수정 없음)."
    return metrics, [_v121("en_slop_phrase", "en_slop", message, fix, detail,
                           line=line, quote=_clip(first[1], 48))]


def en_contrastive_struct(full_text: str, masked_nq: str,
                          cfg: dict[str, Any]) -> tuple[dict[str, Any], list[Finding]]:
    """en_contrastive_struct — it's not X it's Y / not just X but Y / worth noting / hedges / enthusiasm."""
    thr = cfg.get("thresholds", {})
    doc_warn = int(thr.get("doc_count_warn", 2))
    counts: dict[str, int] = {}
    total = 0
    first: tuple[int, str] | None = None
    labels: dict[str, str] = {}
    for fam in cfg.get("families", []):
        rx = re.compile(fam["pattern"], re.IGNORECASE)
        ms = list(rx.finditer(masked_nq))
        counts[fam["key"]] = len(ms)
        labels[fam["key"]] = fam.get("label", fam["key"])
        total += len(ms)
        if ms and (first is None or ms[0].start() < first[0]):
            first = (ms[0].start(), ms[0].group(0))
    metrics = {"total": total, "families": counts}
    if total < doc_warn or first is None:
        return metrics, []
    line = base.offset_to_line(full_text, first[0])
    active = ", ".join(k for k, v in counts.items() if v)
    detail = dict(metrics, threshold_doc_count=doc_warn, active=active)
    message = f"영문 대조·헤지·감탄 구조 {total}회 (기준 <{doc_warn}): {active}"
    fix = "It's not X, it's Y / not just X, but Y 류 대조 구문과 상투 헤지를 직접 서술로 바꾸세요."
    return metrics, [_v121("en_contrastive_struct", "en_slop", message, fix, detail,
                           line=line, quote=_clip(first[1], 48))]


_FORMAL_SUFFIXES = (("습니다", "습니다"), ("입니다", "입니다"), ("합니다", "합니다"),
                    ("됩니다", "됩니다"), ("니다", "니다"))


def _formal_ending(display: str) -> str | None:
    d = display.strip().rstrip(".!?\"'”’」』。")
    for suffix, name in _FORMAL_SUFFIXES:
        if d.endswith(suffix):
            return name
    return None


def shorts_same_ending_run(sent_items: list[tuple[base.Paragraph, dict[str, Any]]],
                           cfg: dict[str, Any],
                           line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> tuple[dict[str, Any], list[Finding]]:
    """shorts_same_ending_run — 4+ consecutive sentences with the same formal ending (~습니다/~입니다)."""
    thr = cfg.get("thresholds", {})
    min_run = int(thr.get("run_warn", 4))
    best: dict[str, Any] = {"run": 0, "ending": None}
    run = 0
    prev: str | None = None
    start: tuple[base.Paragraph, dict[str, Any]] | None = None
    for p, s in sent_items:
        cls = _formal_ending(s["display"])
        if cls is None:
            run = 0
            prev = None
            continue
        if cls == prev:
            run += 1
        else:
            run = 1
            start = (p, s)
        if run > best["run"] and start is not None:
            best = {"run": run, "ending": cls, "p": start[0], "s": start[1]}
        prev = cls
    metrics = {"longest_run": best["run"], "ending": best["ending"]}
    if best["run"] < min_run or best["ending"] is None:
        return metrics, []
    p0, s0 = best["p"], best["s"]
    detail = dict(metrics, threshold_run=min_run)
    message = f"같은 끝말(~{best['ending']}) {best['run']}문장 연속 — 기계 낭독처럼 들립니다"
    fix = "문장 끝을 ~죠/~거든요/~인데요 같은 구어 종결로 섞거나 두 문장을 합치세요."
    return metrics, [_v121("shorts_same_ending_run", "shorts_spoken", message, fix, detail,
                           line=line_of(p0, s0), quote=_clip(s0["display"], 64))]


SPOKEN_END_RE = re.compile(
    r"(?:죠|거든요|인데요|잖아요|네요|군요|어요|아요|해요|예요|이에요|데요|던데요)"
    r"[.!?\"'”’」』]*$"
)


def shorts_spoken_mix(sent_items: list[tuple[base.Paragraph, dict[str, Any]]],
                      cfg: dict[str, Any]) -> tuple[dict[str, Any], list[Finding]]:
    """shorts_spoken_mix — recommended share of spoken endings (~죠/~거든요/~인데요) is 1/4–1/3."""
    thr = cfg.get("thresholds", {})
    min_sent = int(thr.get("min_sentences", 8))
    low = float(thr.get("ratio_min", 0.25))
    high = float(thr.get("ratio_max", 1.0 / 3.0))
    total = len(sent_items)
    spoken = sum(1 for _, s in sent_items if SPOKEN_END_RE.search(s["display"].strip().rstrip(".")))
    ratio = (spoken / total) if total else 0.0
    metrics = {"spoken_sentences": spoken, "sentences": total, "ratio": round(ratio, 3),
               "recommended": [low, round(high, 4)]}
    if total < min_sent or (low <= ratio <= high):
        return metrics, []
    band = "low" if ratio < low else "high"
    message = f"구어 끝말 비율 {ratio:.0%} ({spoken}/{total}) — 권고 1/4~1/3 밖({band})"
    fix = "구어 종결(~죠/~거든요/~인데요)을 4문장에 1~1.3문장 꼴로 섞으세요(사실·수치는 격식체 유지)."
    return metrics, [_v121("shorts_spoken_mix", "shorts_spoken", message, fix,
                           dict(metrics, band=band))]


def shorts_abbrev_spelling(full_text: str, masked: str,
                           cfg: dict[str, Any]) -> tuple[dict[str, Any], list[Finding]]:
    """shorts_abbrev_spelling — abbreviation spellings that a narrator reads as a word (K_A, ETC)."""
    hits: list[tuple[int, str]] = []
    for pat in cfg.get("patterns", []):
        rx = re.compile(pat)
        for m in rx.finditer(masked):
            hits.append((m.start(), m.group(0)))
    hits.sort()
    metrics = {"count": len(hits), "tokens": [tok for _, tok in hits[:8]]}
    if not hits:
        return metrics, []
    findings: list[Finding] = []
    seen: set[int] = set()
    for pos, tok in hits[:6]:
        line = base.offset_to_line(full_text, pos)
        if line in seen:
            continue
        seen.add(line)
        message = f"약어 표기 '{tok}' — 내레이션이 단어처럼 읽힐 수 있음"
        fix = "약어를 풀어 읽을 말로 적거나(예: 케이에이, 등등) 발음을 명시하세요."
        findings.append(_v121("shorts_abbrev_spelling", "shorts_spoken", message, fix,
                              {"token": tok}, line=line, quote=tok, priority=43))
    return metrics, findings


_OPENING_TIME = ("그때", "그날", "이윽고", "잠시", "한참", "다음날", "아침", "저녁",
                 "밤", "새벽", "오후", "오전", "그러던", "얼마")


def narrative_flattening(rel_paras: list[base.Paragraph], rules: dict[str, Any],
                         thresholds: dict[str, Any],
                         line_of: Callable[[base.Paragraph, dict[str, Any]], int]) -> dict[str, Any]:
    """Draft novel-v2 narrative flattening metrics (N-18): affect width, transition diversity, openings."""
    cfg = rules.get("narrative_flattening", {})
    thr = dict(thresholds)
    thr.update(cfg.get("thresholds", {}))
    pos_words = cfg.get("positive", [])
    neg_words = cfg.get("negative", [])
    cues: dict[str, list[str]] = cfg.get("transition_cues", {})
    items = [(p, s) for p in rel_paras for s in p.sentences]
    n = len(items)
    min_sent = int(thr.get("narrative_min_sentences", 8))

    scores: list[float] = []
    affected = 0
    for _, s in items:
        d = s["display"]
        pos = sum(d.count(w) for w in pos_words)
        neg = sum(d.count(w) for w in neg_words)
        if pos + neg == 0:
            scores.append(0.0)
        else:
            affected += 1
            scores.append((pos - neg) / (pos + neg))
    width = (max(scores) - min(scores)) if scores else 0.0
    std = statistics.pstdev(scores) if len(scores) >= 2 else 0.0
    affect_metrics = {"width": round(width, 3), "std": round(std, 3),
                      "affected_sentences": affected, "sentences": n}

    conn_words = {str(e["key"]) for e in rules.get("connectives_ko", [])}
    trans_counts: dict[str, int] = {}
    first_trans: tuple[base.Paragraph, dict[str, Any]] | None = None
    stop = {str(w).lower() for w in rules.get("lexical_tick", {}).get("stopwords", [])}

    def _content(masked_s: str) -> set[str]:
        return {w.lower() for w in base.tokens(masked_s) if len(w) >= 2 and w.lower() not in stop}

    for idx in range(1, n):
        p, s = items[idx]
        d = s["display"].strip().lstrip("\"'“‘(（[")
        t = None
        for key, words in cues.items():
            if any(d.startswith(w) for w in words):
                t = key
                break
        if t is None:
            prev = _content(items[idx - 1][1]["masked"])
            cur = _content(s["masked"])
            if prev and cur and (len(prev & cur) / len(prev | cur)) < float(thr.get("new_topic_jaccard", 0.08)):
                t = "new_topic"
            else:
                t = "continuation"
        trans_counts[t] = trans_counts.get(t, 0) + 1
        if first_trans is None:
            first_trans = (p, s)
    trans_total = sum(trans_counts.values())
    distinct = len(trans_counts)
    trans_dominant = (max(trans_counts.values()) / trans_total) if trans_total else 0.0

    open_counts: dict[str, int] = {}
    first_open: tuple[base.Paragraph, dict[str, Any]] | None = None
    for p, s in items:
        d = s["display"].strip().lstrip("\"'“‘(（[")
        first = d.split()[0] if d else ""
        if first in conn_words:
            kind = "connective"
        elif any(first.startswith(w) for w in _OPENING_TIME):
            kind = "time"
        elif first and first[0] in "이그저" and len(first) <= 6:
            kind = "demonstrative"
        elif first and re.search(r"(?:은|는|이|가|께서|에서)$", first):
            kind = "subject"
        else:
            kind = "other"
        open_counts[kind] = open_counts.get(kind, 0) + 1
        if first_open is None:
            first_open = (p, s)
    open_dominant = (max(open_counts.values()) / n) if n else 0.0

    metrics: dict[str, Any] = {
        "affect": affect_metrics,
        "transitions": {"counts": trans_counts, "distinct": distinct,
                        "dominant_share": round(trans_dominant, 3)},
        "openings": {"counts": open_counts, "dominant_share": round(open_dominant, 3)},
    }
    findings: list[Finding] = []
    if n < min_sent:
        return {"metrics": metrics, "findings": findings}
    if width < float(thr.get("narrative_affect_width_warn", 0.5)):
        fix = "서술문의 정서 극성을 한쪽으로 평평하게 두지 말고, 장면에 맞는 강한 정동과 중립을 섞으세요."
        findings.append(_v121("narrative_affect_width", "narrative_flattening",
                              f"서술문 정서 극성 분포 폭 {width:.2f} (< {float(thr.get('narrative_affect_width_warn', 0.5)):.2f}) — 감정 평탄",
                              fix, affect_metrics))
    if trans_total >= min_sent - 1 and distinct <= int(thr.get("narrative_transition_min_types", 1)):
        fix = "문장 전환이 한 유형만 반복됩니다 — 대조·시간·원인·새 화제 전환을 내용에 맞게 섞으세요."
        findings.append(_v121("narrative_transition_uniform", "narrative_flattening",
                              f"주제 전환 유형 {distinct}종뿐 (전환 {trans_total}회, 최빈 유형 {trans_dominant:.0%})",
                              fix, metrics["transitions"],
                              line=line_of(*first_trans) if first_trans else None))
    if open_dominant >= float(thr.get("narrative_opening_dominant_warn", 0.75)):
        fix = "문장 첫머리 유형이 한 가지로 쏠립니다 — 지시어·접속·시간구·주어를 번갈아 여세요."
        findings.append(_v121("narrative_opening_uniform", "narrative_flattening",
                              f"문장 첫머리 최빈 유형 {open_dominant:.0%} ({max(open_counts, key=open_counts.get)})",
                              fix, metrics["openings"],
                              line=line_of(*first_open) if first_open else None))
    return {"metrics": metrics, "findings": findings}
