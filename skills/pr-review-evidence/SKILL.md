---
name: pr-review-evidence
description: Use when preparing an evidence-backed PR description or visual coding-session recap for a reviewer after work with Codex, Claude Code, or another coding agent.
---

# PR Review Evidence

Make the first PR description easy to scan: what changed, why, what was measured, how the agent worked, and where the change may reach. Session counts are provenance, never a quality score. This skill prepares the author's description; it does not perform the later review.

## Gather

1. Identify the exact coding session, PR or commit, and linked Jira task. For stacked work, identify the base and follow-up PRs from actual links or Git metadata. State when either scope is unavailable; never invent a task link.
2. Gather session facts from the harness actually used. For a local Codex JSONL session, run `python3 scripts/session_facts.py SESSION_ID_OR_PATH --format json` from this skill directory, then `--format markdown` for a badge-table draft. For a local Claude Code JSONL session, use `python3 scripts/claude_session_facts.py SESSION_ID_OR_PATH` with the same format options. These helpers distinguish recorded calls, references, and missing evidence. For another harness, inspect its available session record and report only verifiable counts; show `unknown` when no trustworthy count is available. If work spanned sessions or harnesses, identify each source and aggregate only comparable facts. Use `--include-prompt-text` locally only when needed for history; paraphrase prompts in the PR and never paste raw text or secrets.
3. Read the task, diff, implementation history, and any evaluation output to explain the change. Describe observable before/after behavior and scope. Identify at most three consequential decisions with their recorded reasons or tradeoffs. A choice visible in code is not evidence of its motivation: if the reason is absent, describe the choice without assigning a motive or omit it.
4. Extract only task-relevant measured outcomes. For before/after numbers, include the measure, baseline, result, sample or run basis, and a link to the output. State when the definition or method changed so the values are not directly comparable. Do not substitute prompt counts, file counts, or unsupported estimates for outcome measures. If nothing meaningful was measured, say `No outcome measurement recorded`.
5. Inspect the session's tool responses and relevant source links. **Sources seen** means specific Jira issues, Confluence pages, repository files, prior PRs, or other items whose contents were actually returned or read. A connector being available, a requested call without useful output, and a source named only in a prompt do not establish a read. Give direct links where available. There is no context-completeness denominator or score; the engineer chooses relevant context.
6. Inspect the actual diff and known dependency links to draw the impact map. Include only relationships supported by the code, repository search, linked PRs, or source documents. Mark a consumer **inspected** only when its use of the changed interface was examined; this says nothing about whether it is safe. Mark a known dependency **not inspected** when its impact remains unknown; this does not mean it will break.

## PR description layout

Start with an unheaded **main description of one or two sentences**: the problem, why the change matters, and the chosen direction. Make the PR or changed behavior the subject: `This PR fixes ... by ...`, `It introduces ...`, or `The scorer now ...`. Do not open with agent telemetry, a library name, or an implementation inventory.

Next add `### What changed` with concise bullets about the new behavior and scope. Follow with `### Important decisions`: the approaches tried or considered, why the chosen one won, and any material tradeoff or uncertainty. Mention libraries and implementation mechanics only when they explain a material decision or behavior. Keep facts from the diff separate from inferred intent; omit unsupported reasons and leave no author-to-confirm placeholders.

Then put the verified task link on its own line: `**Jira:** [KEY — task title](task URL)`. Omit the line if no Jira task is linked; do not invent one.

Only then add `### Agent work at a glance` and the helper's two-column badge table. Keep six rows in this order: **Skills used, Connectors used, Prompts, Model, Reasoning, Subagents**. A skill-file read is only a reference; label it **Skills used** only when the session also supports actual use. Mark a connector request without useful output as `requested`. Use gray `unknown` or `none recorded` pills for absent evidence. Under the table add `#### Prompt history` with short chronological paraphrases of the investigation and iterations, without `I prompted`, `I built`, or similar personal narration; group routine adjacent turns in long sessions while preserving decisions and changes in direction.

Then add `### Results` with one to three meaningful outcome measures when available. For comparisons, a compact `Measure | Before | After | Basis` table works well; link the underlying evaluation and put comparability caveats beside the numbers. If there is no relevant measurement, use the single sentence `No outcome measurement recorded.` These results are the author's reported evidence, not an independent review verdict.

Then add `### Sources seen`: one compact line or short list grouped by source type, with a direct link for each item. Use `none confirmed` if no source content can be verified. Do not list a merely mentioned source as seen; mention it separately only when that omission matters to understanding the change.

Then add `### Impact map — where this change reaches`. If this is a stacked PR, put the stack in one line of ordinary Markdown links above the map: base → **this PR** → follow-up. Keep PR sequencing out of the diagram.

The map answers one question: **what interface or component changed, and which known consumers could feel it?** Use a compact GitHub Mermaid `flowchart LR` with one path from this PR to the changed surface and branches to at most three relevant consumers. Use short two-line labels and rounded or pill-shaped nodes. Style this PR in indigo, the changed surface in pale blue, inspected consumers in pale cyan, and known but uninspected consumers in amber. Put **inspected** or **not inspected** in each consumer label; color alone must not carry the meaning. Use solid arrows for established relationships and dotted arrows only for a known consumer whose use of the change was not inspected. Add ordinary Markdown links below the diagram to support the changed surface and consumer nodes; do not rely on Mermaid click links. Omit unsupported branches. If only one useful relationship exists, write a one-line impact note instead of a diagram.

Example shape (illustrative; replace every node with this PR's evidence):

```mermaid
flowchart LR
  P(["PR #242<br/>Expiry events"]) -->|changes| C("SessionExpired<br/>expires_at")
  C --> W(["Web app<br/>inspected"])
  C -.-> A(["Analytics repo<br/>not inspected"])
  classDef current fill:#4338CA,stroke:#3730A3,color:#FFFFFF,stroke-width:1px
  classDef changed fill:#EEF2FF,stroke:#818CF8,color:#312E81,stroke-width:1px
  classDef inspected fill:#ECFEFF,stroke:#67E8F9,color:#155E75,stroke-width:1px
  classDef unknown fill:#FFFBEB,stroke:#FBBF24,color:#78350F,stroke-width:1px
  class P current
  class C changed
  class W inspected
  class A unknown
```

Write the whole PR description in change-focused third person, including decisions, prompt history, measurements, and the impact map. Prefer concrete subjects such as `This PR`, `the scorer`, `the comparison`, or `the manual sample`. Do not use `I`, `we`, `my`, `our`, `you`, or `your` in PR prose, and do not frame the work as the author's or agent's personal accomplishment. Keep the author accountable through specific decisions, evidence, and limits. Preserve the order above. Do not add routine CI status, adversarial-review findings, or a quality verdict to this first-pass format; those belong to subsequent review work. If no PR or diff is available, omit the impact map and state the scope in one sentence. Never invent links, stack relations, consumers, source reads, decisions, or numbers. Produce the complete PR description as best the evidence allows. Do not ask for human review, factual sign-off, or permission; the author can edit the description later.

Badge text is fetched from [Shields.io](https://shields.io/badges/static-badge); keep confidential names out of external badge URLs or use an approved internal image host. When the request authorizes creating or updating the live PR description, post the finished body and verify it. Otherwise, return the full copy-ready description without an approval prompt.
