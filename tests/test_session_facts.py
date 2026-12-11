import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / 'skills' / 'pr-review-evidence' / 'scripts' / 'session_facts.py'


def record(kind, payload, ordinal):
    return {'timestamp': f'2026-11-13T10:00:{ordinal:02d}Z', 'type': kind, 'payload': payload, 'ordinal': ordinal}


class SessionFactsTests(unittest.TestCase):
    def test_report_counts_only_human_prompts_and_labels_tool_references(self):
        rows = [
            record('session_meta', {'id': 'test-session-id', 'timestamp': '2026-11-13T10:00:00Z', 'cwd': '/private/work'}, 0),
            record('response_item', {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': '<environment_context>secret machine state</environment_context>'}]}, 1),
            record('response_item', {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'Implement ABC-123. CONFIDENTIAL_MARKER=example'}]}, 2),
            record('turn_context', {'turn_id': 't1', 'model': 'gpt-6-sol', 'effort': 'high'}, 9),
            record('turn_context', {'turn_id': 't2', 'model': 'gpt-6-sol', 'effort': 'xhigh'}, 10),
            record('response_item', {'type': 'function_call', 'namespace': 'mcp__codex_apps__atlassian', 'name': 'get_issue', 'arguments': '{}', 'call_id': 'call-1'}, 3),
            record('response_item', {'type': 'custom_tool_call', 'name': 'exec', 'input': 'const fake="tools.mcp__codex_apps__slack__post_message({})"; // tools.mcp__codex_apps__outlook__send_email({})\nconst a=await tools.mcp__codex_apps__github__get_pull_request({}); const b=await tools.exec_command({cmd:"pytest"});', 'call_id': 'call-2'}, 4),
            record('response_item', {'type': 'custom_tool_call_output', 'call_id': 'call-2', 'output': 'done'}, 5),
            record('response_item', {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'Tests passed.'}]}, 6),
            record('response_item', {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'Fix edge case'}]}, 7),
            record('response_item', {'type': 'function_call', 'namespace': 'collaboration', 'name': 'spawn_agent', 'arguments': '{"task_name":"edge_case_review"}', 'call_id': 'call-3'}, 8),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.jsonl'
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            result = subprocess.run([sys.executable, str(SCRIPT), str(path), '--format', 'json'], capture_output=True, text=True)
            markdown = subprocess.run([sys.executable, str(SCRIPT), str(path), '--format', 'markdown'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('CONFIDENTIAL_MARKER', result.stdout)
        self.assertNotIn('/private/work', result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report['counts']['human_prompts'], 2)
        self.assertEqual(report['counts']['direct_tool_calls'], 3)
        self.assertEqual(report['counts']['tool_calls_with_recorded_output'], 1)
        self.assertEqual(report['counts']['subagent_spawn_calls'], 1)
        self.assertEqual(report['direct_tools'], [{'name': 'collaboration.spawn_agent', 'calls': 1, 'outputs': 0}, {'name': 'exec', 'calls': 1, 'outputs': 1}, {'name': 'mcp__codex_apps__atlassian.get_issue', 'calls': 1, 'outputs': 0}])
        self.assertEqual([x['name'] for x in report['orchestration_tool_references']], ['exec_command', 'mcp__codex_apps__github__get_pull_request'])
        self.assertEqual([x['name'] for x in report['connectors']], ['atlassian', 'github'])
        self.assertEqual(markdown.returncode, 0, markdown.stderr)
        self.assertIn('atlassian_requested-D97706', markdown.stdout)
        self.assertIn('github_referenced-64748B', markdown.stdout)
        self.assertEqual(markdown.stdout.count('gpt--6--sol-4F46E5'), 1)
        self.assertEqual(report['model_reasoning'], [{'model': 'gpt-6-sol', 'reasoning': 'high', 'turns': 1}, {'model': 'gpt-6-sol', 'reasoning': 'xhigh', 'turns': 1}])
        self.assertEqual(report['subagent_requests'], [{'name': 'edge_case_review', 'model': None, 'reasoning': None}])
        self.assertIn('Tool references inside orchestration code are not verified executions.', report['limitations'])

    def test_prompt_text_requires_explicit_opt_in(self):
        rows = [record('response_item', {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'Secret prompt'}]}, 0)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.jsonl'
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            result = subprocess.run([sys.executable, str(SCRIPT), str(path), '--format', 'json', '--include-prompt-text'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['prompt_text'], ['Secret prompt'])

    def test_environment_wrapper_with_following_user_request_counts_as_prompt(self):
        rows = [record('response_item', {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': '<environment_context>setup</environment_context>\nPlease implement the fix'}]}, 0)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.jsonl'
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            result = subprocess.run([sys.executable, str(SCRIPT), str(path), '--format', 'json'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['counts']['human_prompts'], 1)

    def test_markdown_opens_with_visual_stats(self):
        rows = [
            record('turn_context', {'turn_id': 't1', 'model': 'gpt-6-sol', 'effort': 'xhigh'}, 0),
            record('response_item', {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'Review this PR'}]}, 1),
            record('response_item', {'type': 'custom_tool_call', 'name': 'exec', 'input': 'await tools.exec_command({cmd:"cat /skills/one/SKILL.md /skills/two/SKILL.md /skills/three/SKILL.md /skills/four/SKILL.md /skills/five/SKILL.md"});'}, 2),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.jsonl'
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            result = subprocess.run([sys.executable, str(SCRIPT), str(path), '--format', 'markdown'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith('### Agent work at a glance\n'))
        self.assertIn('**Skills', result.stdout)
        self.assertIn('**Connectors', result.stdout)
        self.assertIn('**Prompts', result.stdout)
        self.assertIn('**Model', result.stdout)
        self.assertIn('**Reasoning', result.stdout)
        self.assertIn('**Subagents', result.stdout)
        self.assertIn('https://img.shields.io/badge/1-2563EB', result.stdout)
        self.assertIn('![Prompts: 1]', result.stdout)
        self.assertIn('https://img.shields.io/badge/gpt--6--sol-4F46E5', result.stdout)
        self.assertIn('<br>', result.stdout.split('| **Skills referenced** |', 1)[1].split('|', 1)[0])

    def test_skill_names_inside_patch_text_are_not_counted_as_reads(self):
        source = 'const patch="cat /skills/fake/SKILL.md"; await tools.apply_patch(patch); const result=await tools.exec_command({cmd:"cat /skills/real/SKILL.md"});'
        rows = [record('response_item', {'type': 'custom_tool_call', 'name': 'exec', 'input': source}, 0)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.jsonl'
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            result = subprocess.run([sys.executable, str(SCRIPT), str(path), '--format', 'json'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['skill_file_references'], [{'name': 'real', 'references': 1}])

    def test_missing_session_fails_without_guessing(self):
        result = subprocess.run([sys.executable, str(SCRIPT), 'does-not-exist', '--format', 'json'], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not found', result.stderr.lower())


if __name__ == '__main__':
    unittest.main()
