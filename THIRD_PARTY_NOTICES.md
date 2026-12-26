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

---

### How to add an attribution
Append a section with: project name, URL, license (SPDX), star count and date if relevant, what was adopted,
what (if anything) was copied, and the upstream copyright line. Pull requests that adopt an idea without
an entry here will be rejected.
