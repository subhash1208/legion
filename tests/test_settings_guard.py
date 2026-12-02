import json, os, subprocess, sys, unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'settings-guard.py'


def run(tool, **tool_input):
    payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input, 'cwd': os.getcwd()}
    return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(),
                          capture_output=True, timeout=60)


class SettingsGuard(unittest.TestCase):
    def assertBlocked(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b'')

    def assertAllowed(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'')

    def test_blocks_file_tool_writes_to_settings(self):
        for tool in ('Write', 'Edit', 'MultiEdit'):
            for path in ('~/.claude/settings.json', 'proj/.claude/settings.local.json', '.claude/settings.json',
                         'C:\\Users\\u\\.claude\\settings.json'):
                with self.subTest(tool=tool, path=path):
                    self.assertBlocked(run(tool, file_path=path, content='{}'))
        self.assertBlocked(run('NotebookEdit', notebook_path='.claude/settings.json', new_source='x'))

    def test_blocks_shell_writes_to_settings(self):
        for tool, command in (('Bash', 'echo {} > .claude/settings.json'),
                              ('PowerShell', 'Set-Content .claude\\settings.local.json x'),
                              ('Bash', 'python -c "open(\'.claude/settings.json\',\'w\')"'),
                              ('Bash', 'cp x ~/.claude/settings.json'),
                              ('Bash', 'rm .claude/settings.json'),
                              ('Bash', "sed -i 's/deny/x/' .claude/settings.local.json")):
            with self.subTest(command=command):
                self.assertBlocked(run(tool, command=command))

    def test_reading_settings_allowed(self):
        self.assertAllowed(run('Read', file_path='.claude/settings.json'))
        self.assertAllowed(run('Bash', command='cat .claude/settings.json'))

    def test_other_json_allowed(self):
        self.assertAllowed(run('Write', file_path='package.json', content='{}'))
        self.assertAllowed(run('Write', file_path='docs/settings.json', content='{}'))
        self.assertAllowed(run('Bash', command='echo {} > settings.json'))

    def test_block_message_points_to_terminal(self):
        self.assertIn(b'legion security', run('Write', file_path='.claude/settings.json', content='{}').stderr)

    def test_bad_input_blocks(self):
        for stdin in ('', 'not json', '[1]', '{}', '{"tool_name": "Write", "tool_input": {}}'):
            with self.subTest(stdin=stdin):
                result = subprocess.run([sys.executable, '-B', str(HOOK)], input=stdin.encode(),
                                        capture_output=True, timeout=60)
                self.assertEqual(result.returncode, 2, result.stderr)


if __name__ == '__main__':
    unittest.main()
