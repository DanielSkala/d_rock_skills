import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / 'skills' / 'pr-review-evidence' / 'scripts' / 'claude_session_facts.py'


def row(kind, content=None, **extra):
    result = {'type': kind, 'sessionId': 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee', 'timestamp': '2026-12-11T12:00:00Z'}
    if content is not None:
        result['message'] = {'role': kind, 'content': content, **extra.pop('message_fields', {})}
    result.update(extra)
    return result


class ClaudeSessionFactsTests(unittest.TestCase):
    def run_script(self, rows, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.jsonl'
            path.write_text(''.join(json.dumps(item) + '\n' for item in rows))
            return subprocess.run([sys.executable, str(SCRIPT), str(path), *args], capture_output=True, text=True)

    def test_counts_confirmed_prompts_tools_skills_and_connectors_without_leaking_text(self):
        rows = [
            row('user', 'CONFIDENTIAL_MARKER=example please fix this', origin={'kind': 'human'}, turnOrigin='human'),
            row('user', 'Injected context', isMeta=True),
            row('user', 'Unclassified user text'),
            row('assistant', [
                {'type': 'tool_use', 'id': 'skill-1', 'name': 'Skill', 'input': {'skill': 'pr-review-evidence'}},
                {'type': 'tool_use', 'id': 'connector-1', 'name': 'mcp__atlassian__get_issue', 'input': {}},
                {'type': 'tool_use', 'id': 'agent-1', 'name': 'Agent', 'input': {'description': 'review alternatives'}},
                {'type': 'tool_use', 'id': 'bash-1', 'name': 'Bash', 'input': {'command': 'cat /tmp/other-skill/SKILL.md'}},
            ], message_fields={'id': 'msg-1', 'model': 'claude-opus-5-5'}, effort='high'),
            row('user', [{'type': 'tool_result', 'tool_use_id': 'connector-1', 'content': 'private issue text'}]),
        ]
        result = self.run_script(rows, '--format', 'json')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('CONFIDENTIAL_MARKER', result.stdout)
        self.assertNotIn('private issue text', result.stdout)
        data = json.loads(result.stdout)
        self.assertEqual(data['counts']['human_prompts'], 1)
        self.assertEqual(data['counts']['unclassified_user_text_messages'], 1)
        self.assertEqual(data['counts']['direct_tool_calls'], 4)
        self.assertEqual(data['counts']['tool_calls_with_recorded_output'], 1)
        self.assertEqual(data['counts']['subagent_spawn_calls'], 1)
        self.assertEqual(data['skills_used'], [{'name': 'pr-review-evidence', 'calls': 1}])
        self.assertEqual(data['skill_file_references'], [{'name': 'other-skill', 'references': 1}])
        self.assertEqual(data['connectors'], [{'name': 'atlassian', 'evidence': ['output recorded', 'recorded call request']}])
        self.assertEqual(data['model_reasoning'], [{'model': 'claude-opus-5-5', 'reasoning': 'high', 'turns': 1}])
        markdown = self.run_script(rows, '--format', 'markdown')
        self.assertIn('**Skills used**', markdown.stdout)
        self.assertIn('1 unclassified user text message(s)', markdown.stdout)
        self.assertNotIn('review alternatives', markdown.stdout)

    def test_prompt_text_requires_opt_in(self):
        rows = [row('user', 'Secret prompt', origin={'kind': 'human'})]
        result = self.run_script(rows, '--format', 'json', '--include-prompt-text')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['prompt_text'], ['Secret prompt'])

    def test_duplicate_tool_ids_are_counted_once(self):
        rows = [
            row('assistant', [{'type': 'tool_use', 'id': 'same-id', 'name': 'Bash', 'input': {'command': 'pwd'}}], message_fields={'id': 'msg-1', 'model': 'claude-opus-5-5'}),
            row('assistant', [{'type': 'tool_use', 'id': 'same-id', 'name': 'Bash', 'input': {'command': 'pwd'}}], message_fields={'id': 'msg-1', 'model': 'claude-opus-5-5'}),
        ]
        result = self.run_script(rows, '--format', 'json')
        self.assertEqual(json.loads(result.stdout)['counts']['direct_tool_calls'], 1)
        self.assertEqual(json.loads(result.stdout)['counts']['assistant_messages'], 1)

    def test_missing_session_fails(self):
        result = subprocess.run([sys.executable, str(SCRIPT), 'not-a-session', '--format', 'json'], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not found', result.stderr.lower())


if __name__ == '__main__':
    unittest.main()
