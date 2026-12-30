# slop_gate v1.2.1 — prose gate reference (bundled)

`slop_gate/` is a deterministic, zero-token **writing gate** for Korean and English prose that
ships beside the code gates. Stdlib only, read-only. CLI:

```bash
python3 slop_gate/slop_gate.py draft.md --mode paper|novel|email|shorts [--strict] [--json out.json]
python3 slop_gate/verify_gates.py --before old.md --after new.md
python3 slop_gate/verify_gates.py --passes 2 --new-evidence --reviser-family claude --judge-family gpt
```

Full docs: `slop_gate/README.md` · machine-readable evidence: `slop_gate/sources_registry.json`.

## v1.2.1 rules — all warn-only, no auto-fix (rerun `slop_gate/slop_gate.py` to verify)

| rule | fires on | threshold | evidence (canonical URL) |
|---|---|---|---|
| `ko_em_dash_density` | body `—` (U+2014); headings/tables/quotes/code excluded | < 500 non-space chars per dash (body ≥500 chars) | <https://github.com/pebblous/korean-tech-writing/blob/main/docs/ai-tells.md> · <https://arxiv.org/abs/2603.27006> |
| `ko_long_sentence_deficit` | sentences ≥100 non-space chars (Korean paper) | < 4% (≥5 sentences) | <https://github.com/eddmpython/hanlint> · <https://github.com/epoko77-ai/im-not-ai> |
| `ko_comma_density` | commas/1k chars + comma-sentence share (quotes, number commas excluded) | ≥42/1k AND ≥36% | <https://github.com/epoko77-ai/im-not-ai> · <https://github.com/Shinwoo-Park/katfishnet> |
| `ko_discourse_opener_tick` | 문두 `그다음`·`첫 번째는`·`~하는 이유가 여기 있다`·`~하는 편이 낫다`·`~인 셈이다` | ≥2 per item per document | <https://github.com/eddmpython/hanlint> |
| `ko_paper_excess_verb` | `시사하*` / `강조하*` (paper, quotes excluded) | ≥2 / ≥3 per document | <https://arxiv.org/abs/2609.07447> · <https://byungjunkim.com/files/paper31.pdf> |
| `en_slop_phrase` | Antislop top 40 phrases + top 20 words (English) | ≥2 per 1,000 words (≥120 words) | <https://arxiv.org/abs/2510.15061> · <https://github.com/sam-paech/antislop-sampler> |
| `en_contrastive_struct` | It's not X it's Y · Not just X but Y · worth noting · it could be argued · enthusiasm markers | ≥2 per document | <https://arxiv.org/abs/2510.15061> · <https://github.com/QRY91/slopsquid> |

Evidence anchors: `~에 대해`·`~를 통해`·`것이다`는 일괄 금지가 아니라 paper 모드 **문단 3회+ 밀집만 warn**
(반증: im-not-ai, 최유숙 2023, 오미형 2015); `ko_ai_sisa`는 error 유지 + `skip_quotes` + N-10·N-34 근거;
`ko_trans_double`에 국립국어원·김순영 2012 앵커.

## Profiles

- `paper` — T1 rules + paragraph-density demotion of `ko_trans_through`/`ko_trans_daehae` + `ko_ai_sisa` skip_quotes.
- `novel` v2 — en_slop_phrase / en_contrastive_struct / ko_em_dash_density + narrative flattening
  metrics (`narrative_affect_width`, `narrative_transition_uniform`, `narrative_opening_uniform`;
  N-18 <https://aclanthology.org/2026.emnlp-main.2433/>, N-19 <https://arxiv.org/abs/2604.03136>).
- `shorts` (new draft) — 같은 끝말 4문장+ 연속(`shorts_same_ending_run`), 예고문 error
  (`shorts_forecast_preview`), 약어 표기(`shorts_abbrev_spelling`: `K_A`, `ETC`), 구어 끝말 혼합
  1/4–1/3(`shorts_spoken_mix`), `amazing`·억지 캐주얼 error. Sources: SHORTS_V4 v4.8 §5-6/§5-6c/§5-6d,
  <https://github.com/IsaacEryn/humanizer-ko>, <https://mededu.jmir.org/2025/1/e80084>.
- `email` — unchanged.

## verify_gates.py (revision guard)

- **Single-pass revision cap** — 1 full pass; a 2nd only with `--new-evidence` + a different
  model-family judge (`--reviser-family` ≠ `--judge-family`); 3+ always fails.
  Evidence: <https://arxiv.org/abs/2612.40127> (humans picked the deeply revised endpoint 8.0% of the time).
- **Semantic-marker diff (8 classes)** — negation(부정·못), deontic(당위), possibility(가능),
  supposition(추정), schedule(예정), still(아직), confirmation(확인), completion(완료).
  Drop → `meaning_marker_dropped` (error); addition → `meaning_marker_added` (warn).
  Concept: <https://github.com/rudalsgecko/korean-auditor> `--pair` (clean-room, no code copied).
- **Over-edit** — ≥150-char sentence changed ≥30% → `over_edit` (warn); whole text ≥50% →
  `over_edit_global` (error).

## Guard rails

Frequency anchors for a human reader — **not an authorship detector** (published detector FPR on
human text: 0–100%, see `sources_registry.json` N-12…N-16). All v1.2.1 rules are warn-only; the
gate never edits text. `slop_gate v1.2` draft (`AST-*` 42 items, B1–B4) stays blocked and is not
included here. Clean room: no code copied from NOASSERTION/NONE repositories; the Antislop phrase
and word lists are Apache-2.0 (attributed in `THIRD_PARTY_NOTICES.md`).
