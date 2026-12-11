#!/usr/bin/env python3
"""Report conservative facts from one local Codex JSONL session."""

import argparse
import ast
import collections
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote


TOOL_REF = re.compile(r"\btools\.([A-Za-z][A-Za-z0-9_]*)\s*\(")
SKILL_FILE = re.compile(r"([A-Za-z0-9_.-]+)[/\\]SKILL\.md\b")
SESSION_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}$")


def locate_session(source, codex_home):
    candidate = Path(source).expanduser()
    if candidate.is_file():
        return candidate
    if not SESSION_ID.fullmatch(source):
        raise FileNotFoundError(f"Session not found: {source}")
    roots = [codex_home / "sessions", codex_home / "archived_sessions"]
    matches = []
    for root in roots:
        if root.exists():
            matches.extend(root.rglob(f"*{source}*.jsonl"))
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FileNotFoundError(f"Session not found: {source}")
    raise ValueError(f"Multiple session files match {source}; pass an exact path")


def message_text(payload):
    content = payload.get("content") or []
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))
    return ""


def is_injected_context(payload):
    text = message_text(payload).strip()
    return text.startswith("<environment_context>") and text.endswith("</environment_context>")


def connector_name(tool_name):
    if "mcp__codex_apps__" in tool_name:
        return tool_name.split("mcp__codex_apps__", 1)[1].split("__", 1)[0].split(".", 1)[0]
    if "mcp__codex_app__" in tool_name:
        return "codex_app"
    if tool_name.startswith("mcp__"):
        return tool_name.split("mcp__", 1)[1].split("__", 1)[0].split(".", 1)[0]
    return None


def code_without_literals(source):
    """Mask JS strings and comments so examples do not become tool calls."""
    output = []
    state = "code"
    index = 0
    while index < len(source):
        char = source[index]
        next_char = source[index + 1] if index + 1 < len(source) else ""
        if state == "code":
            if char in ("'", '"', "`"):
                state = char
                output.append(" ")
            elif char == "/" and next_char == "/":
                state = "line_comment"
                output.extend("  ")
                index += 1
            elif char == "/" and next_char == "*":
                state = "block_comment"
                output.extend("  ")
                index += 1
            else:
                output.append(char)
        elif state in ("'", '"', "`"):
            if char == "\\" and next_char:
                output.extend("  ")
                index += 1
            elif char == state:
                state = "code"
                output.append(" ")
            else:
                output.append("\n" if char == "\n" else " ")
        elif state == "line_comment":
            if char == "\n":
                state = "code"
                output.append("\n")
            else:
                output.append(" ")
        elif state == "block_comment":
            if char == "*" and next_char == "/":
                state = "code"
                output.extend("  ")
                index += 1
            else:
                output.append("\n" if char == "\n" else " ")
        index += 1
    return "".join(output)


def read_skill_names(command):
    """Count only explicit shell reads of skill files, not mentions in examples."""
    if not re.match(r"^\s*(?:cat|sed|head)\b", command):
        return []
    return SKILL_FILE.findall(command)


def skill_reads_in_orchestration(source):
    masked = code_without_literals(source)
    names = []
    for match in re.finditer(r"\btools\.exec_command\s*\(", masked):
        depth = 1
        end = match.end()
        while end < len(masked) and depth:
            if masked[end] == "(":
                depth += 1
            elif masked[end] == ")":
                depth -= 1
            end += 1
        if depth:
            continue
        call = source[match.end():end - 1]
        literal = re.match(r"\s*\{\s*cmd\s*:\s*(\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')", call, re.S)
        if not literal:
            continue
        try:
            command = ast.literal_eval(literal.group(1))
        except (SyntaxError, ValueError):
            continue
        if isinstance(command, str):
            names.extend(read_skill_names(command))
    return names


def report_for(path, include_prompt_text=False):
    direct = collections.Counter()
    referenced = collections.Counter()
    skill_files = collections.Counter()
    counts = collections.Counter()
    model_reasoning = collections.Counter()
    subagent_requests = []
    call_names_by_id = {}
    output_ids = set()
    session = {"id": None, "started_at": None, "forked_from_id": None}
    bad_lines = 0
    compacted = False
    prompts = []

    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                bad_lines += 1
                continue
            kind = row.get("type")
            payload = row.get("payload") or {}
            if not isinstance(payload, dict):
                continue
            if kind == "session_meta":
                session["id"] = session["id"] or payload.get("id") or payload.get("session_id")
                session["started_at"] = session["started_at"] or payload.get("timestamp") or row.get("timestamp")
                session["forked_from_id"] = session["forked_from_id"] or payload.get("forked_from_id")
            elif kind == "turn_context":
                if payload.get("model"):
                    model_reasoning[(payload["model"], payload.get("effort"))] += 1
            elif kind == "compacted":
                compacted = True
            elif kind == "response_item":
                subtype = payload.get("type")
                if subtype == "message":
                    if payload.get("role") == "user":
                        if is_injected_context(payload):
                            counts["injected_context_messages"] += 1
                        else:
                            counts["human_prompts"] += 1
                            if include_prompt_text:
                                prompts.append(message_text(payload) or "[non-text prompt]")
                    elif payload.get("role") == "assistant":
                        counts["assistant_messages"] += 1
                elif subtype == "agent_message":
                    counts["assistant_messages"] += 1
                elif subtype in ("function_call", "custom_tool_call"):
                    name = payload.get("name")
                    namespace = payload.get("namespace")
                    if name:
                        full_name = f"{namespace}.{name}" if namespace else name
                        direct[full_name] += 1
                        counts["direct_tool_calls"] += 1
                        if payload.get("call_id"):
                            call_names_by_id[payload["call_id"]] = full_name
                        if full_name == "spawn_agent" or full_name.endswith(".spawn_agent"):
                            counts["subagent_spawn_calls"] += 1
                            arguments = payload.get("arguments") or payload.get("input") or "{}"
                            try:
                                details = json.loads(arguments) if isinstance(arguments, str) else arguments
                            except json.JSONDecodeError:
                                details = {}
                            if not isinstance(details, dict):
                                details = {}
                            subagent_requests.append({"name": details.get("task_name"), "model": details.get("model"), "reasoning": details.get("reasoning_effort")})
                    source_text = payload.get("input") or payload.get("arguments") or ""
                    if isinstance(source_text, str):
                        if subtype == "custom_tool_call" and name == "exec":
                            for ref in TOOL_REF.findall(code_without_literals(source_text)):
                                referenced[ref] += 1
                            for skill in skill_reads_in_orchestration(source_text):
                                skill_files[skill] += 1
                        elif subtype == "function_call" and name == "exec_command":
                            try:
                                arguments = json.loads(source_text)
                            except json.JSONDecodeError:
                                arguments = {}
                            if isinstance(arguments, dict) and isinstance(arguments.get("cmd"), str):
                                for skill in read_skill_names(arguments["cmd"]):
                                    skill_files[skill] += 1
                elif subtype in ("function_call_output", "custom_tool_call_output"):
                    if payload.get("call_id"):
                        output_ids.add(payload["call_id"])

    outputs = collections.Counter(call_names_by_id[call_id] for call_id in output_ids if call_id in call_names_by_id)

    limitations = [
        "This inventory covers one local session file, not all chats or branches used for a PR.",
        "Tool references inside orchestration code are not verified executions.",
        "A recorded tool output shows a response existed; this report does not judge whether it succeeded or what it contained.",
        "Static extraction may miss dynamic tool calls or calls inside template expressions.",
        "Skill-file read requests are conservative evidence and do not prove activation or compliance; dynamic commands may be missed.",
        "Test outcomes, source comprehension, and code quality are not established by these counts.",
        "Subagent spawn calls count requests, not confirmed distinct completed agents.",
    ]
    if compacted:
        limitations.append("This session contains a compaction; inspect the full transcript for context continuity.")
    if session["forked_from_id"]:
        limitations.append("This is a fork; parent-session activity is outside these counts.")
    if bad_lines:
        limitations.append(f"{bad_lines} malformed JSONL line(s) were skipped.")

    connector_facts = {}
    for name in direct:
        connector = connector_name(name)
        if connector:
            connector_facts.setdefault(connector, set()).add("recorded call request")
            if outputs[name]:
                connector_facts[connector].add("output recorded")
    for name in referenced:
        connector = connector_name(name)
        if connector:
            connector_facts.setdefault(connector, set()).add("orchestration reference")

    result = {
        "session": session,
        "counts": {
            "human_prompts": counts["human_prompts"],
            "injected_context_messages": counts["injected_context_messages"],
            "assistant_messages": counts["assistant_messages"],
            "direct_tool_calls": counts["direct_tool_calls"],
            "tool_calls_with_recorded_output": sum(outputs.values()),
            "subagent_spawn_calls": counts["subagent_spawn_calls"],
        },
        "direct_tools": [{"name": name, "calls": count, "outputs": outputs[name]} for name, count in sorted(direct.items())],
        "orchestration_tool_references": [{"name": name, "references": count} for name, count in sorted(referenced.items())],
        "connectors": [{"name": name, "evidence": sorted(evidence)} for name, evidence in sorted(connector_facts.items())],
        "skill_file_references": [{"name": name, "references": count} for name, count in sorted(skill_files.items())],
        "model_reasoning": [{"model": model, "reasoning": reasoning, "turns": turns} for (model, reasoning), turns in model_reasoning.items()],
        "subagent_requests": subagent_requests,
        "limitations": limitations,
    }
    if include_prompt_text:
        result["prompt_text"] = prompts
    return result


def badge(value, color, alt_label=None):
    def part(text):
        return quote(str(text).replace("-", "--").replace("_", "__").replace(" ", "_"), safe="")

    alt = f"{alt_label}: {value}" if alt_label else str(value)
    alt = alt.replace("[", "").replace("]", "")
    return f"![{alt}](https://img.shields.io/badge/{part(value)}-{color}?style=flat)"


def wrap_badges(items, per_line=4):
    return "<br>".join(" ".join(items[index:index + per_line]) for index in range(0, len(items), per_line))


def as_markdown(report):
    counts = report["counts"]
    used_skills = [badge(item["name"], "7C3AED", "Skill used") for item in report.get("skills_used", [])]
    referenced_skills = [badge(item["name"], "7C3AED", "Skill reference") for item in report["skill_file_references"]]
    connectors = []
    for item in report["connectors"]:
        evidence = item["evidence"]
        if "output recorded" in evidence:
            status, color = "response recorded", "0891B2"
        elif "recorded call request" in evidence:
            status, color = "requested", "D97706"
        else:
            status, color = "referenced", "64748B"
        connectors.append(badge(f"{item['name']} {status}", color, "Connector"))
    models = [badge(model, "4F46E5", "Model") for model in dict.fromkeys(item["model"] for item in report["model_reasoning"])]
    reasoning = [badge(level, "D97706", "Reasoning") for level in dict.fromkeys(item["reasoning"] or "unknown" for item in report["model_reasoning"])]
    rows = [
        ("Skills used" if used_skills else "Skills referenced", wrap_badges(used_skills or referenced_skills) if used_skills or referenced_skills else badge("none recorded", "64748B", "Skills")),
        ("Connectors", wrap_badges(connectors) if connectors else badge("none recorded", "64748B", "Connectors")),
        ("Prompts", badge(counts["human_prompts"], "2563EB", "Prompts")),
        ("Model", " ".join(models) if models else badge("unknown", "64748B", "Model")),
        ("Reasoning", " ".join(reasoning) if reasoning else badge("unknown", "64748B", "Reasoning")),
        ("Subagents", badge(counts["subagent_spawn_calls"], "DB2777", "Subagent requests")),
    ]
    lines = ["### Agent work at a glance", "", "| | |", "|:--|:--|" ]
    lines += [f"| **{label}** | {value} |" for label, value in rows]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", help="Exact Codex session UUID or local JSONL file path")
    parser.add_argument("--format", choices=("json", "markdown"), default="markdown")
    parser.add_argument("--include-prompt-text", action="store_true", help="Include raw user prompt text in JSON for local theme analysis; may contain secrets")
    parser.add_argument("--codex-home", type=Path, default=Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")))
    args = parser.parse_args()
    if args.include_prompt_text and args.format != "json":
        parser.error("--include-prompt-text requires --format json")
    try:
        path = locate_session(args.session, args.codex_home.expanduser())
        result = report_for(path, include_prompt_text=args.include_prompt_text)
    except (FileNotFoundError, ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        sys.stdout.write(as_markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
