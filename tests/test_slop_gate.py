#!/usr/bin/env python3
"""Unit tests for slop_gate v1.2.1 + verify_gates.py (stdlib unittest, no network).

Covers:
  - the seven ATLAS §5 T1 deterministic rules (positive + negative fixtures, quote/code exclusion)
  - the three evidence anchors (rationale, skip_quotes, paper paragraph-density demotion)
  - the new `--mode shorts` profile (ending run, forecast, abbreviation, spoken mix, forced casual)
  - the `--mode novel` v2 enhancements (en_slop_phrase, en_contrastive_struct, narrative flattening)
  - verify_gates.py: single-pass revision cap, 8 semantic-marker diff, 30% over-edit check
  - human golden-set regression (errors=0) and CLI behaviour
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLOP_DIR = ROOT / "slop_gate"
FIXTURES = ROOT / "tests" / "fixtures" / "slop"
sys.path.insert(0, str(SLOP_DIR))

import flattening_signals as fs  # noqa: E402
import slop_gate  # noqa: E402
import verify_gates  # noqa: E402

T1_RULE_KEYS = (
    "ko_em_dash_density", "ko_long_sentence_deficit", "ko_comma_density",
    "ko_discourse_opener_tick", "ko_paper_excess_verb", "en_slop_phrase",
    "en_contrastive_struct",
)
SHORTS_KEYS = ("shorts_same_ending_run", "shorts_spoken_mix", "shorts_abbrev_spelling")
MARKER_KEYS = ("negation", "deontic", "possibility", "supposition", "schedule",
               "still", "confirmation", "completion")


def _rules(text: str, mode: str = "paper") -> list[dict]:
    return slop_gate.lint_text(text, mode=mode, source="<test>")["findings"]


def _has(findings: list[dict], rule: str, severity: str | None = None) -> bool:
    return any(f["rule"] == rule and (severity is None or f["severity"] == severity) for f in findings)


# --- shared fixtures ---------------------------------------------------------
EM_DASH_POS = ("오늘은 길게 이어지는 문장을 하나 썼다 — 그리고 다시 이어서 설명을 덧붙였다. " * 20)
LONG_DEFICIT_POS = ("오늘은 비가 내렸다. 바람도 불었다. 거리는 조용했다. 사람들은 우산을 들었다. "
                    "버스는 늦게 왔다. 우리는 기다렸다.")
LONG_DEFICIT_NEG = LONG_DEFICIT_POS + (
    " 수면 부족은 작업 기억의 용량보다 갱신 효율을 먼저 떨어뜨린다는 점이 성인 42명을 대상으로 한 실험에서 "
    "확인되었고, 반응 시간은 열여덟 퍼센트 길어졌으며 특히 삼백 과제에서 두 집단의 차이가 가장 두드러졌다는 "
    "결과가 보고되었고, 이는 수면 박탈이 전전두엽의 억제 조절을 약화한다는 기존 연구와 맞물린다.")
COMMA_POS = "오늘은 비가 내렸고, 바람이 불었으며, 거리는 조용했다. " * 10
DISCOURSE_POS = ("그다음 날에는 비가 왔다. 해가 뜨자 사람들이 나왔다. 그다음 주에는 눈이 왔다. "
                 "모두가 집으로 돌아갔다.")
EN_SLOP_POS = (
    "The detective took a deep breath before opening the heavy door of the old house. She watched the rain "
    "fall on the empty street and counted every window near the river bank while the wind moved slowly "
    "through the trees. He took a deep breath and stepped inside the hall, where the lamp flickered twice "
    "above the table. Outside, the cold air pushed against the shutters and nobody spoke for a long moment "
    "as the clock struck midnight in the quiet town. A dog barked somewhere beyond the fence, and then the "
    "yard was still again while the two of them waited for the morning light to reach the roof. The town was "
    "quiet and the road was empty, and the morning sun rose slowly over the hills while the river carried "
    "the leaves away to the sea."
)
EN_CONTRASTIVE_POS = "It's not a bug, it's a feature. The plan is not just fast but also cheap."
NARRATIVE_FLAT = ("그는 문을 열었다. 그는 방 안을 살폈다. 그는 책상 위를 보았다. 그는 서랍을 열었다. "
                  "그는 종이를 꺼냈다. 그는 글자를 읽었다. 그는 시계를 보았다. 그는 자리에서 일어났다. "
                  "그는 창문을 닫았다.")
NARRATIVE_RICH = (
    "비가 내렸다. 그는 기뻤다. 창밖은 어두웠다. 그녀는 웃었다. 방은 조용했다. 그는 슬펐다. 문이 열렸다. "
    "그녀는 울었다. 그는 미소 지었다. 그러나 창문은 닫혔다. 하지만 곧 다시 열렸다. 그녀는 두려웠다. "
    "오후 햇빛이 들었다. 그는 편안했다. 그녀는 기뻤고 그는 슬펐다. 그러나 그들은 웃었다."
)
OVER_EDIT_BEFORE = (
    "수면 부족은 작업 기억의 용량보다 갱신 효율을 먼저 떨어뜨리며, 성인 42명을 대상으로 한 실험에서 "
    "박탈 조건의 정확률은 6%포인트 낮았고 반응 시간은 18% 길었으며, 특히 3-back 과제에서 두 집단의 "
    "차이가 가장 두드러졌다는 점이 보고되었고, 이 패턴은 수면 박탈이 전전두엽의 억제 조절을 약화한다는 "
    "기존 연구와 맞물린다.")
OVER_EDIT_AFTER = (
    "수면 부족은 작업 기억의 용량보다 갱신 효율을 먼저 떨어뜨리며, 어른 마흔두 명에게 시킨 시험에서 "
    "잠을 못 잔 조건의 맞힘 비율은 여섯 퍼센트 포인트 내렸고 걸린 시간은 열여덟 퍼센트 늘었으며, 특히 "
    "삼백 과제에서 두 무리의 차이가 가장 크게 벌어졌다는 보고가 나왔고, 이 모습은 잠이 모자랄 때 뇌 "
    "앞부분의 제어가 약해진다는 선행 영상 연구와 이어진다.")


# ---------------------------------------------------------------------------
# 1. assets / registry
# ---------------------------------------------------------------------------
class SlopGateV121AssetsTest(unittest.TestCase):
    def test_version_and_modes(self):
        self.assertEqual(slop_gate.VERSION, "1.2.1")
        rules = slop_gate.load_rules()
        self.assertEqual(rules["version"], "1.2.1")
        for mode in ("paper", "novel", "email", "shorts"):
            self.assertIn(mode, rules["modes"])
        self.assertTrue(rules["modes"]["novel"].get("narrative_flattening"))
        self.assertIn("ko_flatness", rules["modes"]["shorts"]["disabled"])

    def test_seven_t1_rules_are_declared_warn_only(self):
        rules = slop_gate.load_rules()
        v121 = rules["v121_rules"]
        for key in T1_RULE_KEYS:
            self.assertIn(key, v121, key)
            entry = v121[key]
            self.assertEqual(entry["severity"], "warn")
            self.assertTrue(entry.get("rationale"), f"rationale 누락: {key}")
            self.assertTrue(entry.get("fix"), f"fix 누락: {key}")
            self.assertTrue(entry.get("sources"), f"sources 누락: {key}")
            self.assertTrue(entry.get("source_urls"), f"source_urls 누락: {key}")
            for url in entry["source_urls"]:
                self.assertTrue(url.startswith("http"), url)
        for key in SHORTS_KEYS:
            self.assertIn(key, v121, key)
            self.assertEqual(v121[key]["severity"], "warn")

    def test_registry_is_self_contained_and_resolves_every_source(self):
        rules = slop_gate.load_rules()
        reg = json.loads((SLOP_DIR / "sources_registry.json").read_text(encoding="utf-8"))
        ids = {s["id"] for s in reg["sources"]}
        for entry in reg["sources"]:
            self.assertTrue(entry.get("url"), entry["id"])
            self.assertTrue(entry.get("citation"), entry["id"])
        for key in T1_RULE_KEYS + SHORTS_KEYS:
            for sid in rules["v121_rules"][key]["sources"]:
                self.assertIn(sid, ids, f"{key} -> {sid}")
        for sid in rules["narrative_flattening"]["sources"]:
            self.assertIn(sid, ids)
        for term in rules["terms_ko"] + rules["terms_en"]:
            for sid in term.get("sources", []):
                self.assertIn(sid, ids, f"{term['key']} -> {sid}")
        self.assertIn("verify_gates", reg["rules"])
        self.assertEqual(len(reg["anchors"]), 3)
        self.assertIn("QRY91/slopsquid", " ".join(reg["clean_room"]["repos_not_copied"]))

    def test_three_evidence_anchors_are_attached_to_existing_terms(self):
        rules = slop_gate.load_rules()
        by_key = {t["key"]: t for t in rules["terms_ko"] + rules["terms_en"]}
        self.assertTrue(by_key["ko_ai_sisa"].get("skip_quotes"))
        self.assertIn("N-10", by_key["ko_ai_sisa"]["sources"])
        self.assertIn("N-34", by_key["ko_ai_sisa"]["sources"])
        self.assertEqual(by_key["ko_trans_through"].get("paper_para_density"), 3)
        self.assertEqual(by_key["ko_trans_daehae"].get("paper_para_density"), 3)
        self.assertIn("N-31", by_key["ko_trans_double"]["sources"])
        self.assertIn("N-32", by_key["ko_trans_through"]["sources"])


# ---------------------------------------------------------------------------
# 2. T1 rules — positive / negative
# ---------------------------------------------------------------------------
class SlopGateV121RuleTest(unittest.TestCase):
    def test_ko_em_dash_density_positive_and_negative(self):
        self.assertTrue(_has(_rules(EM_DASH_POS), "ko_em_dash_density", "warn"))
        plain = EM_DASH_POS.replace(" — ", ", ")
        self.assertFalse(_has(_rules(plain), "ko_em_dash_density"))

    def test_ko_em_dash_ignores_heading_code_and_quote(self):
        text = ("# 제목 — 부제 — 또 부제\n\n"
                "```\n코드 — 줄표 — 여기 — 저기\n```\n\n"
                "> 인용 — 줄표 — 인용\n\n"
                "본문은 줄표 없이 차분하게 이어지는 이야기를 담고 있다. " * 12)
        self.assertFalse(_has(_rules(text), "ko_em_dash_density"))

    def test_ko_long_sentence_deficit(self):
        self.assertTrue(_has(_rules(LONG_DEFICIT_POS), "ko_long_sentence_deficit", "warn"))
        self.assertFalse(_has(_rules(LONG_DEFICIT_NEG), "ko_long_sentence_deficit"))

    def test_ko_comma_density(self):
        self.assertTrue(_has(_rules(COMMA_POS), "ko_comma_density", "warn"))
        low = "오늘은 비가 내렸다. 바람이 불었다. 거리는 조용했다. 사람들이 나왔다. 버스가 늦게 왔다. 우리는 기다렸다."
        self.assertFalse(_has(_rules(low), "ko_comma_density"))

    def test_ko_comma_ignores_number_commas(self):
        text = ("예산은 1,234원이고 인원은 5,678명이며 기간은 9,012일이다. " * 8)
        self.assertFalse(_has(_rules(text), "ko_comma_density"))

    def test_ko_discourse_opener_tick(self):
        self.assertTrue(_has(_rules(DISCOURSE_POS), "ko_discourse_opener_tick", "warn"))
        once = "그다음 날에는 비가 왔다. 해가 뜨자 사람들이 나왔다."
        self.assertFalse(_has(_rules(once), "ko_discourse_opener_tick"))
        quoted = ('"그다음"이라고 적었고 "그다음"이라고 또 적었다. 사람들은 그 말을 오래 기억했다. '
                  '그리고 다시 한 번 그 문장을 읽었다.')
        self.assertFalse(_has(_rules(quoted), "ko_discourse_opener_tick"))

    def test_ko_paper_excess_verb(self):
        text = "이 결과는 정책이 바뀌었음을 시사한다. 아울러 후속 연구의 필요성을 시사했다."
        self.assertTrue(_has(_rules(text, "paper"), "ko_paper_excess_verb", "warn"))
        self.assertFalse(_has(_rules(text, "novel"), "ko_paper_excess_verb"))
        quoted = '선행 연구는 "이 결과가 위험을 시사한다"고 적었다. 다시 말해 위험을 시사한다는 주장이다.'
        # the quoted occurrence is ignored, so only one unquoted 시사하* remains -> no warn
        self.assertFalse(_has(_rules(quoted, "paper"), "ko_paper_excess_verb"))

    def test_en_slop_phrase(self):
        self.assertTrue(_has(_rules(EN_SLOP_POS, "novel"), "en_slop_phrase", "warn"))
        self.assertTrue(_has(_rules(EN_SLOP_POS, "paper"), "en_slop_phrase", "warn"))
        self.assertFalse(_has(_rules(EN_SLOP_POS, "email"), "en_slop_phrase"))
        clean = ("The committee reviewed the budget for the new library. Members asked two questions about "
                 "staffing and then voted to postpone the decision until next month. The chair closed the "
                 "meeting at noon and reminded everyone to send written comments before Friday afternoon.")
        self.assertFalse(_has(_rules(clean, "novel"), "en_slop_phrase"))

    def test_en_slop_phrase_ignores_code_and_quotes(self):
        code = ("```\nHe took a deep breath and took a deep breath again.\n```\n\n"
                "The committee reviewed the budget for the new library and asked two questions about staffing. "
                "Members then voted to postpone the decision until next month and left the room quietly. "
                "The chair closed the meeting at noon and reminded everyone to send comments before Friday.")
        self.assertFalse(_has(_rules(code, "novel"), "en_slop_phrase"))

    def test_en_contrastive_struct(self):
        self.assertTrue(_has(_rules(EN_CONTRASTIVE_POS, "novel"), "en_contrastive_struct", "warn"))
        one = "It's not a bug, it's a feature."
        self.assertFalse(_has(_rules(one, "novel"), "en_contrastive_struct"))

    def test_paper_paragraph_density_demotion_for_translationese_anchor(self):
        two = "표본은 여러 연구를 통해 분석되었고 임상 적용을 통해 확산되었다. 결과는 분명했다."
        self.assertFalse(_has(_rules(two, "paper"), "ko_trans_through", "error"))
        self.assertFalse(_has(_rules(two, "paper"), "ko_trans_through", "warn"))
        three = ("표본은 여러 연구를 통해 분석되었고 임상 적용을 통해 확산되었으며 정책을 통해 "
                 "반영되었다. 결과는 분명했다.")
        self.assertTrue(_has(_rules(three, "paper"), "ko_trans_through", "warn"))

    def test_ko_ai_sisa_skips_quotes(self):
        quoted = '연구자는 "이 결과는 큰 변화를 시사한다"고 적었다.'
        self.assertFalse(_has(_rules(quoted, "paper"), "ko_ai_sisa"))
        plain = "이 결과는 큰 변화를 시사한다."
        self.assertTrue(_has(_rules(plain, "paper"), "ko_ai_sisa", "error"))


# ---------------------------------------------------------------------------
# 3. shorts profile
# ---------------------------------------------------------------------------
class SlopGateShortsModeTest(unittest.TestCase):
    def test_same_ending_run(self):
        four = "이 영상은 시작되었습니다. 첫 장면은 바다였습니다. 파도가 높았습니다. 배가 흔들렸습니다."
        self.assertTrue(_has(_rules(four, "shorts"), "shorts_same_ending_run", "warn"))
        three = "이 영상은 시작되었습니다. 첫 장면은 바다였습니다. 파도가 높았습니다."
        self.assertFalse(_has(_rules(three, "shorts"), "shorts_same_ending_run"))

    def test_forecast_preview_is_error_in_shorts_only(self):
        text = "이제 그 비밀에 대해 말씀드리겠습니다."
        found = _rules(text, "shorts")
        self.assertTrue(_has(found, "shorts_forecast_preview", "error"))
        self.assertFalse(_has(_rules(text, "paper"), "shorts_forecast_preview"))

    def test_abbrev_spelling(self):
        text = "표본 K_A와 ETC 표기를 썼습니다."
        self.assertTrue(_has(_rules(text, "shorts"), "shorts_abbrev_spelling", "warn"))
        self.assertFalse(_has(_rules(text, "paper"), "shorts_abbrev_spelling"))

    def test_spoken_ending_mix_band(self):
        low = ("첫 번째 사실은 이렇습니다. 두 번째 사실도 있습니다. 세 번째로 강조합니다. 네 번째로 확인합니다. "
               "다섯 번째로 정리합니다. 여섯 번째로 말합니다. 일곱 번째로 보여 줍니다. 여덟 번째로 끝냅니다. "
               "아홉 번째로 남습니다. 열 번째로 마칩니다.")
        self.assertTrue(_has(_rules(low, "shorts"), "shorts_spoken_mix", "warn"))
        ok = ("이 사실은 놀랍죠. 숫자는 이렇습니다. 그렇다면 왜일까요. 계산은 간단합니다. "
              "다음 근거도 있거든요. 자료는 여기 있습니다. 반대 사례도 있습니다. 결론은 분명합니다. "
              "다시 보시죠. 이제 정리합니다.")
        self.assertFalse(_has(_rules(ok, "shorts"), "shorts_spoken_mix"))

    def test_forced_casual_and_amazing_are_shorts_only(self):
        self.assertTrue(_has(_rules("That is pretty cool, huh?", "shorts"), "shorts_forced_casual", "error"))
        self.assertTrue(_has(_rules("This result is amazing.", "shorts"), "shorts_amazing", "error"))
        self.assertFalse(_has(_rules("This result is amazing.", "paper"), "shorts_amazing"))

    def test_shorts_disables_flatness_and_conclusion_buried(self):
        text = "데이터가 많다. 모델이 크다. 학습이 빠르다. 결과가 좋다."
        self.assertTrue(any(f["group"] == "ko_flatness" for f in _rules(text, "paper")))
        self.assertFalse(any(f["group"] == "ko_flatness" for f in _rules(text, "shorts")))


# ---------------------------------------------------------------------------
# 4. novel v2 profile
# ---------------------------------------------------------------------------
class SlopGateNovelV2Test(unittest.TestCase):
    def test_narrative_flattening_metrics_only_in_novel(self):
        rep_novel = slop_gate.lint_text(NARRATIVE_FLAT, mode="novel", source="n.md")
        self.assertIn("narrative_flattening", rep_novel["metrics"]["v121"])
        rep_paper = slop_gate.lint_text(NARRATIVE_FLAT, mode="paper", source="n.md")
        self.assertNotIn("narrative_flattening", rep_paper["metrics"]["v121"])

    def test_narrative_flattening_warns_on_flat_text(self):
        flat = _rules(NARRATIVE_FLAT, "novel")
        self.assertTrue(_has(flat, "narrative_affect_width", "warn"))
        self.assertTrue(_has(flat, "narrative_opening_uniform", "warn"))
        self.assertTrue(_has(flat, "narrative_transition_uniform", "warn"))
        rich = _rules(NARRATIVE_RICH, "novel")
        for rule in ("narrative_affect_width", "narrative_opening_uniform", "narrative_transition_uniform"):
            self.assertFalse(_has(rich, rule), rule)

    def test_novel_v2_en_rules(self):
        self.assertTrue(_has(_rules(EN_SLOP_POS, "novel"), "en_slop_phrase", "warn"))
        self.assertTrue(_has(_rules(EN_CONTRASTIVE_POS, "novel"), "en_contrastive_struct", "warn"))

    def test_english_document_skips_korean_narrative_metrics(self):
        rep = slop_gate.lint_text(EN_SLOP_POS, mode="novel", source="en.md")
        self.assertNotIn("narrative_flattening", rep["metrics"]["v121"])


# ---------------------------------------------------------------------------
# 5. verify_gates — revision cap + semantic-marker diff + over-edit
# ---------------------------------------------------------------------------
class VerifyGatesTest(unittest.TestCase):
    def test_eight_semantic_marker_classes(self):
        self.assertEqual(tuple(verify_gates.SEMANTIC_MARKERS), MARKER_KEYS)

    def test_marker_dropped_is_error(self):
        before = "이 약은 효과가 없을 수 있다. 용량은 10mg이다."
        after = "이 약은 효과가 있다. 용량은 10mg이다."
        _m, found = verify_gates.semantic_marker_diff(before, after)
        dropped = [f for f in found if f["rule"] == "meaning_marker_dropped"]
        self.assertTrue(dropped)
        self.assertEqual(dropped[0]["severity"], "error")
        markers = {f["detail"]["marker"] for f in dropped}
        self.assertIn("negation", markers)
        self.assertIn("possibility", markers)

    def test_marker_added_is_warn(self):
        before = "이 문장은 담백하다."
        after = "이 문장은 반드시 정리해야 한다."
        _m, found = verify_gates.semantic_marker_diff(before, after)
        added = [f for f in found if f["rule"] == "meaning_marker_added"]
        self.assertTrue(added)
        self.assertEqual(added[0]["severity"], "warn")
        self.assertIn("deontic", {f["detail"]["marker"] for f in added})

    def test_unchanged_markers_produce_no_findings(self):
        before = "실험은 세 번 반복했다. 평균은 94.2%였다."
        after = "실험은 세 번 반복했다. 평균은 94.2%로 집계됐다."
        _m, found = verify_gates.semantic_marker_diff(before, after)
        self.assertEqual(found, [])

    def test_over_edit_sentence_warns_at_30_percent(self):
        m, found = verify_gates.over_edit_findings(OVER_EDIT_BEFORE, OVER_EDIT_AFTER)
        over = [f for f in found if f["rule"] == "over_edit"]
        self.assertTrue(over, m)
        self.assertEqual(over[0]["severity"], "warn")
        self.assertGreaterEqual(over[0]["detail"]["change_ratio"], 0.30)
        self.assertLess(m["global_change_ratio"], 0.50)

    def test_minor_edit_is_clean(self):
        after = OVER_EDIT_BEFORE.replace("성인 42명", "성인 45명")
        m, found = verify_gates.over_edit_findings(OVER_EDIT_BEFORE, after)
        self.assertEqual(found, [])
        self.assertLess(m["global_change_ratio"], 0.05)

    def test_global_rewrite_is_error(self):
        _m, found = verify_gates.over_edit_findings(
            OVER_EDIT_BEFORE, "완전히 다른 문장이다. 전혀 상관없는 내용을 길게 적는다.")
        rules = {f["rule"]: f["severity"] for f in found}
        self.assertEqual(rules.get("over_edit_global"), "error")

    def test_revision_cap(self):
        self.assertEqual(verify_gates.check_revision_cap(1), [])
        two_plain = verify_gates.check_revision_cap(2)
        self.assertEqual(two_plain[0]["rule"], "revision_cap_exceeded")
        self.assertEqual(two_plain[0]["severity"], "error")
        same_family = verify_gates.check_revision_cap(
            2, new_evidence=True, reviser_family="claude", judge_family="claude")
        self.assertEqual(same_family[0]["rule"], "cross_family_judge_required")
        cross_family = verify_gates.check_revision_cap(
            2, new_evidence=True, reviser_family="claude", judge_family="gpt")
        self.assertEqual(cross_family, [])
        three = verify_gates.check_revision_cap(
            3, new_evidence=True, reviser_family="claude", judge_family="gpt")
        self.assertEqual(three[0]["rule"], "revision_cap_exceeded")

    def test_cli_before_after_exit_codes_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_b = Path(tmp) / "b.md"
            bad_a = Path(tmp) / "a.md"
            bad_b.write_text("이 약은 효과가 없을 수 있다. 용량은 10mg이다.", encoding="utf-8")
            bad_a.write_text("이 약은 효과가 있다. 용량은 10mg이다.", encoding="utf-8")
            good_b = Path(tmp) / "gb.md"
            good_a = Path(tmp) / "ga.md"
            good_b.write_text("실험은 세 번 반복했다. 평균은 94.2%였다.", encoding="utf-8")
            good_a.write_text("실험은 세 번 반복했다. 평균은 94.2%로 집계됐다.", encoding="utf-8")
            out = Path(tmp) / "report.json"
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code_bad = verify_gates.main(["--before", str(bad_b), "--after", str(bad_a),
                                              "--quiet", "--json", str(out)])
                code_good = verify_gates.main(["--before", str(good_b), "--after", str(good_a), "--quiet"])
                code_missing = verify_gates.main(["--before", str(Path(tmp) / "nope.md"),
                                                  "--after", str(good_a), "--quiet"])
                code_cap = verify_gates.main(["--passes", "2", "--new-evidence",
                                              "--reviser-family", "claude", "--judge-family", "gpt",
                                              "--quiet"])
                code_cap_bad = verify_gates.main(["--passes", "2", "--quiet"])
            self.assertEqual(code_bad, 1)
            self.assertEqual(code_good, 0)
            self.assertEqual(code_missing, 2)
            self.assertEqual(code_cap, 0)
            self.assertEqual(code_cap_bad, 1)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "FAIL")
            self.assertEqual(data["tool"], "verify_gates.py")
            self.assertEqual(data["version"], "1.2.1")


# ---------------------------------------------------------------------------
# 6. human golden-set regression + CLI
# ---------------------------------------------------------------------------
GOLDEN = (
    ("human_golden_en_emerson_1841.md", "paper", 1),
    ("human_golden_kr_unswa_1924.md", "novel", 0),
    ("kr_paper_clean.md", "paper", 1),
    ("en_paper_clean.md", "paper", 0),
    ("en_tech_report_clean.md", "paper", 1),
)


class HumanGoldenRegressionTest(unittest.TestCase):
    def test_human_golden_zero_errors(self):
        for name, mode, warn_cap in GOLDEN:
            with self.subTest(file=name, mode=mode):
                rep = slop_gate.lint_file(FIXTURES / name, mode=mode)
                errs = [f for f in rep["findings"] if f["severity"] == "error"]
                self.assertEqual(errs, [], msg=[(f["rule"], f.get("quote")) for f in errs])
                self.assertEqual(rep["error_count"], 0)
                self.assertLessEqual(rep["warn_count"], warn_cap,
                                     msg=[(f["rule"], f.get("quote")) for f in rep["findings"]])


class SlopGateCliTest(unittest.TestCase):
    def test_strict_exit_codes_and_json(self):
        bad = FIXTURES / "kr_paper_slop.md"
        good = FIXTURES / "kr_paper_clean.md"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "slop.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code_bad = slop_gate.main([str(bad), "--mode", "paper", "--strict", "--quiet"])
                code_good = slop_gate.main([str(good), "--mode", "paper", "--strict", "--quiet"])
                code_bad_nostrict = slop_gate.main([str(bad), "--mode", "paper", "--quiet"])
                code_json = slop_gate.main([str(bad), "--mode", "paper", "--strict",
                                            "--json", str(out), "--quiet"])
            self.assertEqual(code_bad, 1)
            self.assertEqual(code_good, 0)
            self.assertEqual(code_bad_nostrict, 0)
            self.assertEqual(code_json, 1)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["version"], "1.2.1")
            self.assertEqual(data["files"][0]["status"], "FAIL")
            self.assertEqual(data["files"][0]["mode"], "paper")

    def test_shorts_mode_cli_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "script.md"
            p.write_text("이 사실은 놀랍죠. 숫자는 이렇습니다. 그렇다면 왜일까요. 계산은 간단합니다.", encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = slop_gate.main([str(p), "--mode", "shorts"])
            self.assertEqual(code, 0)
            self.assertIn("mode=shorts", buf.getvalue())

    def test_masking_prevents_new_rule_false_positives(self):
        text = (
            "# 제목 — 부제\n\n"
            "본문은 차분하게 썼다.\n\n"
            "```\n그다음 그다음 — took a deep breath — It's not a bug, it's a feature.\n```\n\n"
            "인라인 `그다음`과 `—`는 측정하지 않는다."
        )
        for mode in ("paper", "novel", "shorts"):
            rep = slop_gate.lint_text(text, mode=mode, source="mask.md")
            self.assertEqual(rep["error_count"], 0,
                             msg=[(f["rule"], f.get("quote")) for f in rep["findings"]])
            for rule in ("ko_em_dash_density", "ko_discourse_opener_tick", "en_slop_phrase",
                         "en_contrastive_struct"):
                self.assertFalse(_has(rep["findings"], rule), f"{rule} leaked through masking")

    def test_strip_quoted_preserves_length(self):
        s = '그는 "그다음 — 시사한다"라고 말했다.'
        stripped = fs.strip_quoted(s)
        self.assertEqual(len(stripped), len(s))
        self.assertNotIn("그다음", stripped)
        self.assertIn("라고 말했다", stripped)


if __name__ == "__main__":
    unittest.main(verbosity=2)
