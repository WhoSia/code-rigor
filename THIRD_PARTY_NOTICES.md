# THIRD_PARTY_NOTICES

`code-rigor` is released under the MIT License (see `LICENSE`).
This file records every third-party project whose **ideas, schema or structure** were adopted,
the license under which they were published, and what (if anything) was copied.
Copyright in each upstream work remains with its respective authors; see each repository's `LICENSE` file.

Verification date: **2026-12-26**. Star counts were read from the GitHub API at that time.

---

## 1. addyosmani/agent-skills — MIT
- Source: https://github.com/addyosmani/agent-skills (126,776★ at 2026-12-26)
- Adopted: three-tier eval structure (structural / trigger-routing / behavioral), the `evals.json` idea
  (`prompt` + `expectations[]` + optional `kind`), and the append-only rejected-change ledger pattern.
- Copied text/code: **none** (schema re-implemented in `evals/run_eval.py`, `evals/trigger_check.py`, `evals/cases/trigger.json`).
- Notice: © the addyosmani/agent-skills authors, MIT License.

## 2. obra/superpowers — MIT
- Source: https://github.com/obra/superpowers (343,767★ at 2026-12-26)
- Adopted: workflow ordering (spec → plan → small slice → verify → declare), "verification before completion"
  as a hard gate, and the practice of testing a skill against a headless agent.
- Copied text/code: **none** (the 5-step loop in `SKILL.md` is an original paraphrase).
- Notice: © the superpowers authors, MIT License.

## 3. ciembor/agent-rules-books — MIT
- Source: https://github.com/ciembor/agent-rules-books (3,572★ at 2026-12-26)
- Adopted: "one classic = one compact rule card" and multi-length rule presentation
  (Tier 1 in `SKILL.md`, Tier 2 in `references/classics.md`, one-line rules in the gate catalogue).
- Copied text/code: **none**.
- Notice: © ciembor, MIT License.

## 4. hyhmrright/brooks-lint — MIT
- Source: https://github.com/hyhmrright/brooks-lint (1,628★ at 2026-12-26)
- Adopted: finding shape "what can break → reproducible example → fix", and a replay table as evidence.
- Copied text/code: **none**.
- Notice: © hyhmrright, MIT License.

## 5. kyy-logs/code-review-gate-skill — MIT
- Source: https://github.com/kyy-logs/code-review-gate-skill (530★ at 2026-12-26)
- Adopted: JSON report → exit-code gate decision; the reviewer never edits the code under review (read-only checker).
- Copied text/code: **none**.
- Notice: © kyy-logs, MIT License.

## 6. Zhen-Bo/smell-check — MIT
- Source: https://github.com/Zhen-Bo/smell-check (241★ at 2026-12-26)
- Adopted: evidence-ranked findings (file, line, severity, rule id).
- Copied text/code: **none**.
- Notice: © Zhen-Bo, MIT License.

## 7. sanyuan0704/sanyuan-skills — MIT
- Source: https://github.com/sanyuan0704/sanyuan-skills (4,020★ at 2026-12-26)
- Adopted: skill-audit checklist items (structure, description vocabulary, token efficiency).
- Copied text/code: **none**.
- Notice: © sanyuan0704, MIT License.

## 8. DietrichGebert/ponytail — MIT
- Source: https://github.com/DietrichGebert/ponytail (219,783★ at 2026-12-26)
- Adopted: YAGNI-first phrasing ("the best code is the code you never wrote") as a design bias in the gate fixes.
- Copied text/code: **none**.
- Notice: © DietrichGebert, MIT License.

## 9. agentsmd/agents.md — MIT
- Source: https://github.com/agentsmd/agents.md (26,224★ at 2026-12-26)
- Adopted: `--format agents` output that renders findings as an AGENTS.md checklist.
- Copied text/code: **none**.
- Notice: © the agents.md authors, MIT License.

## 10. vercel-labs/skills — MIT
- Source: https://github.com/vercel-labs/skills (45,109★ at 2026-12-26)
- Adopted: directory layout compatible with `npx skills add WhoSia/code-rigor --path skills/code-rigor`.
- Copied text/code: **none**.
- Notice: © Vercel Labs, MIT License.

## 11. Agent Skills specification — public specification (agentskills.io)
- Source: https://agentskills.io/specification (linked from anthropics/skills `spec/agent-skills-spec.md`)
- Adopted: `SKILL.md` frontmatter fields (`name`, `description`, `license`, `compatibility`, `metadata`)
  and progressive-disclosure layout. Specification text was not copied.
- Copied text/code: **none** — all prompts and fixtures in `evals/` were written originally; the skill structure follows the specification only.
- Notice: Agent Skills is an open specification; no license claim is made over it by this project.

## 12. Information-only references (IDEA_ONLY — no text, code or assets copied)

| Project | License status (2026-12-26) | What we took (idea only) |
|---|---|---|
| mksglu/context-mode | source-available, **NOASSERTION** | "keep tool output out of context; print a short summary + a one-line next action" → `--brief`, `NEXT:` line |
| humanlayer/12-factor-agents | **NOASSERTION** | general agent-design vocabulary (not copied) |
| bmad-code-org/BMAD-METHOD | **NOASSERTION** | general methodology comparison only |
| anthropics/skills | repo-level **NONE** (some skills Apache-2.0; document skills proprietary) | none — only the public specification it links to |
| anthropics/claude-code | **NONE** | none |
| openai/codex, Aider-AI/aider | Apache-2.0 | general harness ideas (no code) |
| PatrickJS/awesome-cursorrules | CC0-1.0 | no restriction; nothing copied |
| cloudflare/security-audit-skill, github/spec-kit, Fission-AI/OpenSpec, gsd-build/get-shit-done, wshobson/agents, VoltAgent/claude-code-skills, microsoft/skills, microsoft/SkillOpt, and others | MIT (verified live) | landscape comparison only |

## 13. Classic literature

Citations in `SKILL.md`, `references/classics.md`, and the `classic` field of gate findings refer to
published works whose identifiers (DOI/ISBN) were verified against Crossref and OpenLibrary.
No copyrighted text from those works is reproduced; titles and bibliographic facts are cited under fair use.

## 14. slop_gate v1.2.1 — prose gate sources (2026-12-30)

`slop_gate/` (v1.2.1) adds Korean/English prose rules. Evidence and rule rationales live in
`slop_gate/sources_registry.json`. Licenses were checked 2026-12-30.

### Lists adopted with license
- **sam-paech/antislop-sampler** — Apache-2.0
  (<https://github.com/sam-paech/antislop-sampler>): the top-40 phrase list and top-20 word list
  from `slop_phrases_2025-04-07.json` / `slop_words_2025-04-07.json` are embedded in
  `slop_gate/rules_kr_en.json` (`v121_rules.en_slop_phrase`) and cross-checked against Antislop
  paper Tables 4–5. No code copied. © the antislop-sampler authors, Apache-2.0.
- **WhoSia/C3X `research/active/writing_agentic/slop_lint.py` v1.0.0** (commit `c30fa44`,
  first-party) — vendored unmodified as `slop_gate/slop_lint_v1.py` for masking / paragraph /
  sentence helpers; same author as this repository.

### Idea, statistic or concept only (no code or list copied)
| Project | License (2026-12-30) | What was used |
|---|---|---|
| eddmpython/hanlint | MIT | Korean sentence statistics → `ko_long_sentence_deficit`, `ko_discourse_opener_tick` |
| epoko77-ai/im-not-ai | MIT | comma / long-sentence statistics and falsifications → `ko_comma_density`, anchor ① |
| IsaacEryn/humanizer-ko | MIT | spoken-scripts ending run and 1/4–1/3 mix → `shorts_same_ending_run`, `shorts_spoken_mix` |
| rudalsgecko/korean-auditor | MIT | `--pair` meaning-marker / over-edit concept (clean-room re-implementation in `verify_gates.py`) |
| ongsi2/munchekit | MIT | "lint never edits / do not add claims" design principle |
| DaleSeo/korean-skills | MIT | surveyed; thresholds rejected as contradicting own corpus |
| pebblous/korean-tech-writing | NOASSERTION | em-dash thresholds and T1 statistics (numbers cited only) |
| QRY91/slopsquid | NONE | structural regex frequencies (numbers cited only) |
| Shinwoo-Park/katfishnet | none | comma sentence share 61% vs 26% (methodology citation only) |
| sam-paech/slop-score | NOASSERTION | not adopted (context only) |
| Burntgogi/ai-slop-thresher | SPL-P 1.2 §6 | not adopted (reference only) |
| yerimoh/ScientificSlop, jiwonMe/slopsans-kr | NONE / NOASSERTION | not adopted (context only) |

### Papers and public documents cited (facts cited, no text reproduced)
Paech et al. 2025 Antislop (<https://arxiv.org/abs/2510.15061>, CC BY 4.0) · Lee, Fisher &
Levinstein 2026 (<https://arxiv.org/abs/2612.40127>) · Aron Lee 2026
(<https://arxiv.org/abs/2609.07447>) · 구슬·김가연·김병준 2026
(<https://byungjunkim.com/files/paper31.pdf>) · Freeburg 2026
(<https://arxiv.org/abs/2603.27006>) · Li et al. 2026 Narrative Flattening
(<https://aclanthology.org/2026.emnlp-main.2433/>) · Russell et al. 2026 StoryScope
(<https://arxiv.org/abs/2604.03136>) · Jones et al. 2025 JMIR
(<https://mededu.jmir.org/2025/1/e80084>) · 김순영 2012 새국어생활 · 최유숙 2023 · 오미형 2015 ·
김지혜 2026 · Roongta et al. 2026 SlopBench (<https://arxiv.org/abs/2609.33905>) · Park, Jeong &
Kim 2026 (<https://aclanthology.org/2026.emnlp-industry.109/>) · Liang et al. 2023
(<https://arxiv.org/abs/2304.02819>) · Pratama 2025 · Sun et al. 2026 · Tüker et al. 2026.
Human golden fixtures: 현진건 「운수 좋은 날」(1924, public domain) excerpt and R. W. Emerson
"Self-Reliance" (1841, public domain) excerpt, via Korean Wikisource / Project Gutenberg.

---

### How to add an attribution
Append a section with: project name, URL, license (SPDX), star count and date if relevant, what was adopted,
what (if anything) was copied, and the upstream copyright line. Pull requests that adopt an idea without
an entry here will be rejected.
