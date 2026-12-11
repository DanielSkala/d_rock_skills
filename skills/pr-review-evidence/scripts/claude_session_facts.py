#!/usr/bin/env python3
"""Report conservative facts from one local Claude Code JSONL session."""

import argparse
import collections
import json
import re
import sys
from pathlib import Path

from session_facts import as_markdown, connector_name, read_skill_names


SESSION_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}$")


def locate_session(source, claude_home):
    candidate = Path(source).expanduser()
    if candidate.is_file():
        return candidate
    if not SESSION_ID.fullmatch(source):
        raise FileNotFoundError(f"Session not found: {source}")
    root = claude_home / "projects"
    matches = list(root.rglob(f"{source}.jsonl")) if root.exists() else []
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FileNotFoundError(f"Session not found: {source}")
    raise ValueError(f"Multiple session files match {source}; pass an exact path")


def user_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(block.get("text", "") for block in content if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str))
    return ""


def report_for(path, include_prompt_text=False):
    counts = collections.Counter()
    tools = collections.Counter()
    model_reasoning = collections.Counter()
    skill_reads = collections.Counter()
    skills_used = collections.Counter()
    connectors = {}
    tool_names_by_id = {}
    output_ids = set()
    seen_tool_ids = set()
    seen_assistant_ids = set()
    subagents = []
    prompts = []
    session = {"id": None, "started_at": None, "forked_from_id": None}
    malformed = 0

    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if not isinstance(row, dict):
                continue
            kind = row.get("type")
            session["id"] = session["id"] or row.get("sessionId")
            session["started_at"] = session["started_at"] or row.get("timestamp")
            message = row.get("message") if isinstance(row.get("message"), dict) else {}
            content = message.get("content")

            if kind == "user":
                if isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("tool_use_id"):
                            output_ids.add(block["tool_use_id"])
                prompt = user_text(content).strip()
                if not prompt or row.get("isMeta") or row.get("isSidechain"):
                    continue
                origin = row.get("origin")
                confirmed = row.get("turnOrigin") == "human" or (isinstance(origin, dict) and origin.get("kind") == "human")
                if confirmed:
                    counts["human_prompts"] += 1
                    if include_prompt_text:
                        prompts.append(prompt)
                else:
                    counts["unclassified_user_text_messages"] += 1

            elif kind == "assistant":
                assistant_id = message.get("id") or row.get("uuid")
                if assistant_id is None or assistant_id not in seen_assistant_ids:
                    counts["assistant_messages"] += 1
                    if assistant_id is not None:
                        seen_assistant_ids.add(assistant_id)
                    if message.get("model"):
                        model_reasoning[(message["model"], row.get("effort") or row.get("perTurnEffort"))] += 1
                if not isinstance(content, list):
                    continue
                for block in content:
                    if not isinstance(block, dict) or block.get("type") != "tool_use":
                        continue
                    tool_id = block.get("id")
                    if tool_id and tool_id in seen_tool_ids:
                        continue
                    if tool_id:
                        seen_tool_ids.add(tool_id)
                    name = block.get("name")
                    if not isinstance(name, str) or not name:
                        continue
                    tools[name] += 1
                    counts["direct_tool_calls"] += 1
                    if tool_id:
                        tool_names_by_id[tool_id] = name
                    connector = connector_name(name)
                    if connector:
                        connectors.setdefault(connector, set()).add("recorded call request")
                    details = block.get("input") if isinstance(block.get("input"), dict) else {}
                    if name in ("Agent", "Task"):
                        counts["subagent_spawn_calls"] += 1
                        subagents.append({"name": details.get("description") or details.get("name"), "model": details.get("model"), "reasoning": details.get("effort")})
                    elif name == "Skill":
                        skill_name = details.get("skill") or details.get("name")
                        if isinstance(skill_name, str) and skill_name:
                            skills_used[skill_name] += 1
                    elif name == "Bash" and isinstance(details.get("command"), str):
                        for skill_name in read_skill_names(details["command"]):
                            skill_reads[skill_name] += 1

    outputs = collections.Counter(tool_names_by_id[tool_id] for tool_id in output_ids if tool_id in tool_names_by_id)
    for tool_name, output_count in outputs.items():
        connector = connector_name(tool_name)
        if connector and output_count:
            connectors.setdefault(connector, set()).add("output recorded")
    limitations = [
        "This inventory covers one local Claude Code session file, not all chats or branches used for a PR.",
        "Only user messages explicitly marked as human count as prompts; unclassified user text is reported separately.",
        "Tool outputs show responses existed, not whether they succeeded or what they contained.",
        "Skill-file reads are references, not proof of skill activation; only recorded Skill tool calls count as skills used.",
        "Subagent calls count requests, not completed agents; model/reasoning counts are assistant message records, not user turns.",
        "Source comprehension, test outcomes, and code quality are not established by these counts.",
    ]
    if malformed:
        limitations.append(f"{malformed} malformed JSONL line(s) were skipped.")
    report = {
        "session": session,
        "counts": {
            "human_prompts": counts["human_prompts"],
            "unclassified_user_text_messages": counts["unclassified_user_text_messages"],
            "assistant_messages": counts["assistant_messages"],
            "direct_tool_calls": counts["direct_tool_calls"],
            "tool_calls_with_recorded_output": sum(outputs.values()),
            "subagent_spawn_calls": counts["subagent_spawn_calls"],
        },
        "direct_tools": [{"name": name, "calls": count, "outputs": outputs[name]} for name, count in sorted(tools.items())],
        "orchestration_tool_references": [],
        "connectors": [{"name": name, "evidence": sorted(evidence)} for name, evidence in sorted(connectors.items())],
        "skills_used": [{"name": name, "calls": count} for name, count in sorted(skills_used.items())],
        "skill_file_references": [{"name": name, "references": count} for name, count in sorted(skill_reads.items())],
        "model_reasoning": [{"model": model, "reasoning": reasoning, "turns": messages} for (model, reasoning), messages in model_reasoning.items()],
        "subagent_requests": subagents,
        "limitations": limitations,
    }
    if include_prompt_text:
        report["prompt_text"] = prompts
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", help="Exact Claude Code session UUID or local JSONL file path")
    parser.add_argument("--format", choices=("json", "markdown"), default="markdown")
    parser.add_argument("--include-prompt-text", action="store_true", help="Include confirmed human prompt text in JSON for local analysis; may contain secrets")
    parser.add_argument("--claude-home", type=Path, default=Path.home() / ".claude")
    args = parser.parse_args()
    if args.include_prompt_text and args.format != "json":
        parser.error("--include-prompt-text requires --format json")
    try:
        path = locate_session(args.session, args.claude_home.expanduser())
        report = report_for(path, include_prompt_text=args.include_prompt_text)
    except (FileNotFoundError, ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        sys.stdout.write(as_markdown(report))
        ambiguous = report["counts"]["unclassified_user_text_messages"]
        if ambiguous:
            print(f"\n{ambiguous} unclassified user text message(s) were excluded from the prompt count.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
