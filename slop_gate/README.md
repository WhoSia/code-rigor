# slop_gate v1.2.1 — deterministic anti-slop writing gate (bundled with code-rigor)

A zero-token, stdlib-only (Python 3.10+) **writing gate** for Korean and English prose.
It is the companion of the code gates in `gates/`: same philosophy (rules live in JSON +
code, the finding carries a one-line fix and its evidence), different surface (prose, not
source code). Read-only: it never edits the text it inspects.

v1.2.1 adds the ATLAS §5–§6 layer on top of the v1.1.0 bundle:

| piece | what |
|---|---|
| 7 deterministic rules (ATLAS §5 T1) | `ko_em_dash_density`, `ko_long_sentence_deficit`, `ko_comma_density`, `ko_discourse_opener_tick`, `ko_paper_excess_verb`, `en_slop_phrase`, `en_contrastive_struct` — **all warn-only, no auto-fix** |
| 3 evidence anchors | rationale + `sources` on `ko_trans_through` / `ko_trans_daehae` (paragraph 3+ density only in paper), `ko_ai_sisa` (`skip_quotes`, N-10·N-34), `ko_trans_double` (국립국어원·김순영 2012) |
| `--mode shorts` (new) | same-ending run (`~습니다`×4+), preview ban (`말씀드리겠습니다`), abbreviation spelling (`K_A`, `ETC`), spoken ending mix 1/4–1/3, forced-casual / `amazing` bans |
| `--mode novel` v2 | `en_slop_phrase`, `en_contrastive_struct`, `ko_em_dash_density` warn + narrative flattening metrics (affect width, transition diversity, sentence openings) |
| `verify_gates.py` | single-pass revision cap (1 pass; 2nd only with new evidence + cross-family judge), 8 semantic-marker diff, 30% over-edit check (150+ char sentence), 50% global rewrite abort |
| `sources_registry.json` | self-contained evidence registry: 34 sources with canonical URLs + rule→source map (no `ATLAS.md` needed) |

The v1.2 draft (542-term `terms_ko`, `AST-*` 42 items, B1–B4) stays blocked and untouched;
v1.2.1 does not include or resolve those decisions.

## Quick start

```bash
python3 slop_gate/slop_gate.py draft.md --mode paper            # human report
python3 slop_gate/slop_gate.py draft.md --mode paper --strict   # exit 1 on errors
python3 slop_gate/slop_gate.py script.md --mode shorts --json out.json
python3 slop_gate/slop_gate.py story.md --mode novel

# revision guard (after a rewrite pass)
python3 slop_gate/verify_gates.py --before draft.md --after revised.md
python3 slop_gate/verify_gates.py --passes 2 --new-evidence \
    --reviser-family claude --judge-family gpt
```

Exit codes: `0` no errors (warnings allowed unless `--strict`), `1` errors (or warnings under
`--strict`), `2` usage/IO. `--version` prints `1.2.1`.

## v1.2.1 rules (ATLAS §5 T1 — warn only, never auto-fix)

| rule | fires on | threshold | evidence |
|---|---|---|---|
| `ko_em_dash_density` | body `—` (U+2014); headings/tables/quotes/code excluded | ≥1 per 500 non-space chars (300–500 = warn, <300 = warn+fix; body ≥500 chars) | pebblous ai-tells T1 (139k chars, 256→477 chars/dash) — <https://github.com/pebblous/korean-tech-writing/blob/main/docs/ai-tells.md>; Freeburg 2026, human 3.23/1k words (range 0.33–17.12) — <https://arxiv.org/abs/2603.27006> |
| `ko_long_sentence_deficit` | share of sentences ≥100 non-space chars (Korean, paper) | < 4% with ≥5 sentences | hanlint, human 4.6–15.5% vs machine 0.2–0.3% — <https://github.com/eddmpython/hanlint>; im-not-ai 8.1 vs 91.3/1k — <https://github.com/epoko77-ai/im-not-ai> |
| `ko_comma_density` | commas/1k chars AND comma-sentence share (quotes, number commas excluded) | ≥42/1k chars AND ≥36% sentences | im-not-ai 49.1 vs 33.4; KatFishNet LLM 61% vs human 26% — <https://github.com/Shinwoo-Park/katfishnet> |
| `ko_discourse_opener_tick` | 문두 `그다음`(116×), `첫 번째는`(42×), `~하는 이유가 여기 있다`(630×), `~하는 편이 낫다`(34×), `~인 셈이다`(32×) | per item ≥2 per document | hanlint (1.55M human sentences vs 360 machine texts) |
| `ko_paper_excess_verb` | `시사하*` / `강조하*` (paper mode, quotes excluded) | 시사하* ≥2; 강조하* ≥3 per document | Aron Lee 2026, 시사하다 21.4% vs 5.3% expected in 398,296 KCI abstracts — <https://arxiv.org/abs/2609.07447>; 구슬·김가연·김병준 2026, ~880k KCI abstracts — <https://byungjunkim.com/files/paper31.pdf> |
| `en_slop_phrase` | Antislop top 40 phrases + top 20 words (English documents, quotes/code excluded) | ≥2 per 1,000 words (≥120 words) | Paech et al. 2025 Antislop (67 models) — <https://arxiv.org/abs/2510.15061>; Apache-2.0 phrase/word lists — <https://github.com/sam-paech/antislop-sampler> |
| `en_contrastive_struct` | `It's not X, it's Y` (6.3×), `Not just X, but Y` (4.0×), `worth noting` (3.0×), `it could be argued / one might say` (2.5×), `great question / fascinating / compelling` (5.0×) | ≥2 per document | Antislop <https://arxiv.org/abs/2510.15061>; slopsquid structural regex frequencies (numbers cited only) — <https://github.com/QRY91/slopsquid> |

### Evidence anchors (rationale, not new code)

1. **`~에 대해` · `~를 통해` · `것이다` are not blanket bans.** im-not-ai's own corpus found human
   prose uses them 3× / 2.5–3× / 2× more; 최유숙 2023 and 오미형 2015 argue translationese has its
   own function and readability is not settled. In `paper` mode `ko_trans_through` and
   `ko_trans_daehae` therefore fire only when **one paragraph holds ≥3 hits** (`paper_para_density`),
   as a warn — never as a blanket error.
2. **`ko_ai_sisa`** keeps its existing error but now uses `skip_quotes` (quoted text excluded), with
   N-10 (Aron Lee 2026) and N-34 (구슬 et al. 2026) grounds attached.
3. **`ko_trans_double`** carries the 국립국어원 새국어생활 / 김순영 2012 translationese typology as
   its anchor.

## Profiles

| mode | changes in v1.2.1 |
|---|---|
| `paper` | T1 rules on; `ko_trans_through`/`ko_trans_daehae` paragraph-density warn; `ko_ai_sisa` `skip_quotes` |
| `novel` | v1.2.1 adds `en_slop_phrase`, `en_contrastive_struct`, `ko_em_dash_density` and **narrative flattening** metrics: `narrative_affect_width`, `narrative_transition_uniform`, `narrative_opening_uniform` (warn-only; Korean narration; N-18 <https://aclanthology.org/2026.emnlp-main.2433/>, N-19 <https://arxiv.org/abs/2604.03136>). Prose edits are run separately from structure gates (N-19). |
| `email` | unchanged |
| `shorts` (new draft) | disables `ko_flatness` and `ko_conclusion_buried`, weakens `hedge`/translationese/causal to warn; adds `shorts_same_ending_run` (4+ same formal ending), `shorts_spoken_mix` (spoken endings 1/4–1/3), `shorts_abbrev_spelling` (`K_A`, `ETC`), `shorts_forecast_preview` (error), `shorts_amazing` / `shorts_forced_casual` (error). Sources: SHORTS_V4 v4.8 §5-6·§5-6c·§5-6d, IsaacEryn humanizer-ko spoken-scripts, Jones et al. 2025 JMIR <https://mededu.jmir.org/2025/1/e80084> |

## verify_gates.py — revision guard

Grounded in Lee, Fisher & Levinstein 2026 (<https://arxiv.org/abs/2612.40127>: humans chose the
deeply revised endpoint only 8.0% of the time while Claude judges chose it 98–100% and GPT
69–86%) and the `--pair` concept from korean-auditor
(<https://github.com/rudalsgecko/korean-auditor>, clean-room re-implementation — no code copied).

- **Single-pass revision cap** — 1 full revision pass. A 2nd pass needs `--new-evidence` **and** a
  judge from a different model family (`--reviser-family` ≠ `--judge-family`). 3+ passes always fail.
  `revision_cap_exceeded` (error), `cross_family_judge_required` (error).
- **Semantic-marker diff (8 classes)** — `negation`(부정·못), `deontic`(당위), `possibility`(가능),
  `supposition`(추정), `schedule`(예정), `still`(아직), `confirmation`(확인), `completion`(완료).
  A drop → `meaning_marker_dropped` (error); an addition → `meaning_marker_added` (warn); quotes
  excluded.
- **Over-edit check** — a sentence ≥150 chars changed ≥30% → `over_edit` (warn); whole-text change
  ≥50% → `over_edit_global` (error).

## Files

- `slop_gate.py` — CLI + lint core (v1.2.1).
- `rules_kr_en.json` — rule data (version 1.2.1): terms, `v121_rules`, `narrative_flattening`, modes.
- `flattening_signals.py` — v1.1.0 humanize indicators + v1.2.1 metric functions (em dash, comma,
  discourse ticks, paper verbs, en phrases, en contrastive, shorts, narrative flattening).
- `slop_lint_v1.py` — vendored masking/paragraph/sentence helpers (WhoSia/C3X `slop_lint.py` v1.0.0,
  commit `c30fa44`), unmodified.
- `verify_gates.py` — revision cap + semantic-marker diff + over-edit guard.
- `sources_registry.json` — self-contained evidence registry (34 sources + rule→source map).
- `../tests/test_slop_gate.py`, `../tests/fixtures/slop/` — 40 tests; human golden fixtures
  (현진건 「운수 좋은 날」 1924 excerpt, R. W. Emerson 1841 excerpt) + clean/slop fixtures.

## Clean room

Ideas, numbers and public lists only. No code was copied from the NOASSERTION/NONE repositories
cited for evidence (`Burntgogi/ai-slop-thresher`, `QRY91/slopsquid`,
`pebblous/korean-tech-writing`, `sam-paech/slop-score`, `Shinwoo-Park/katfishnet`,
`yerimoh/ScientificSlop`, `jiwonMe/slopsans-kr`). The English phrase/word lists come from
`sam-paech/antislop-sampler` (Apache-2.0, attributed in `THIRD_PARTY_NOTICES.md`).

These are frequency anchors for a human reader, **not an authorship detector**: published
detector false-positive rates on human text range 0–100% (see registry N-12…N-16). Every v1.2.1
rule is warn-only and the gate never edits text.
