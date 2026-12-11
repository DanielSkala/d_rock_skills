# d_rock_skills

Portable [Agent Skills](https://agentskills.io/specification) for coding agents. Each skill lives in `skills/<name>/` with a `SKILL.md` and any scripts it needs. This repository can hold more skills over time.

## Available skills

| Skill | Purpose |
|:--|:--|
| [`pr-review-evidence`](skills/pr-review-evidence/SKILL.md) | Draft a PR description that explains the change, consequential decisions, measured results, coding-session evidence, sources seen, and the change's reach. |

## Install

Clone this repository once:

```bash
git clone https://github.com/DanielSkala/d_rock_skills.git ~/.local/share/d_rock_skills
```

Link the skill into the agent you use. These commands do not overwrite an existing skill of the same name:

**Codex** (personal skills, all projects):

```bash
mkdir -p ~/.agents/skills
ln -s "$HOME/.local/share/d_rock_skills/skills/pr-review-evidence" ~/.agents/skills/pr-review-evidence
```

**Claude Code** (personal skills, all local projects):

```bash
mkdir -p ~/.claude/skills
ln -s "$HOME/.local/share/d_rock_skills/skills/pr-review-evidence" ~/.claude/skills/pr-review-evidence
```

For project-only use, put the skill folder under `.agents/skills/` for Codex or `.claude/skills/` for Claude Code. Other harnesses that implement Agent Skills can use the same `skills/pr-review-evidence` folder in their documented skills directory. A shell and Python 3.9+ are needed only for the optional local session-statistics helpers; the writing workflow still works when a harness has no compatible session log. See the [Codex skill locations](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills) and [Claude Code skill locations](https://code.claude.com/docs/en/skills#choose-where-skills-load).

If the destination already exists, inspect it before replacing it. In particular, a personal skill with this name can take precedence over a team-distributed copy. To update a clone, run `git -C ~/.local/share/d_rock_skills pull`.

## Use

Invoke `$pr-review-evidence` in Codex or `/pr-review-evidence` in Claude Code, or ask the agent to prepare the PR description. Provide the PR or commit and the coding session if they are not already in the current context. The skill produces a complete description and posts it only when the request authorizes a live PR update.

The opening explains the problem and behavior change. It is followed by **What changed**, **Important decisions**, the Jira link when verified, **Agent work at a glance**, prompt history, results, sources seen, and an impact map when the diff supports one. The stats are provenance, not a quality score.

## Local session facts

The helpers use only Python's standard library. Run them from the skill folder:

```bash
python3 scripts/session_facts.py CODEX_SESSION_ID_OR_JSONL_PATH --format json
python3 scripts/claude_session_facts.py CLAUDE_SESSION_ID_OR_JSONL_PATH --format json
```

Use `--format markdown` for a badge-table draft. Codex sessions are sought under `~/.codex/sessions` and `~/.codex/archived_sessions`; Claude Code sessions under `~/.claude/projects`. An exact JSONL path also works. The Claude helper counts only messages explicitly marked as human prompts and reports other user-text messages separately. Both helpers distinguish actual tool calls from references and report limits in their JSON output. For other harnesses, the skill uses whatever session evidence is available and marks unsupported statistics `unknown`.

The helpers do not print raw prompt text by default. `--include-prompt-text --format json` enables it for local analysis and may expose secrets; do not paste that output into a PR. Badge images use Shields.io, so remove confidential names from badge URLs before publishing a description.

## Check the package

```bash
python3 -m unittest discover -s tests -v
```
