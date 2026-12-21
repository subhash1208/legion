import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'settings-guard.py'
SECURITY_MESSAGE = 'Loosening security is done only by you, in your own terminal'
ASK = 'Legion check:'


class SecurityGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.legion = Path(tmp.name) / 'legion'
        self.project = Path(tmp.name) / 'project'
        self.legion.mkdir()
        self.project.mkdir()

    def record_mode(self, mode):
        (self.legion / 'security.json').write_text(json.dumps({'mode': mode}), encoding='utf-8')

    def run_hook(self, command):
        env = {k: v for k, v in os.environ.items() if k not in ('LEGION_HOME', 'CLAUDE_PLUGIN_DATA')}
        env.update(LEGION_HOME=str(self.legion), CLAUDE_PLUGIN_DATA=str(self.legion / 'data'),
                   CLAUDE_PROJECT_DIR=str(self.project))
        payload = {'tool_name': 'Bash', 'tool_input': {'command': command}, 'cwd': str(self.project),
                   'session_id': 'test-session'}
        return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode('utf-8'),
                              capture_output=True, env=env, timeout=60)

    def assert_allowed(self, command):
        result = self.run_hook(command)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))

    def assert_asks(self, command):
        result = self.run_hook(command)
        err = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 2, err)
        self.assertIn(ASK, err)
        self.assertNotIn(SECURITY_MESSAGE, err)

    def assert_blocked(self, command):
        result = self.run_hook(command)
        err = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 2, err)
        self.assertIn(SECURITY_MESSAGE, err)
        self.assertNotIn(ASK, err)


class SecurityWordTest(SecurityGuardTest):
    def test_security_reason_file_names_with_security_word_allowed(self):
        self.assert_allowed("cd /d/Projects/legion && git add installer/security.py tests/test_security_step.py && grep -c '(a|b)' x")

    def test_security_reason_security_json_under_home_read_only_allowed(self):
        self.assert_allowed('grep mode $HOME/notes/security.json')

    def test_security_reason_security_as_part_of_path_not_ask(self):
        self.assert_allowed('legion $X installer/security.py')


class FailClosedAskTest(SecurityGuardTest):
    def test_security_reason_legion_security_with_variable_asks(self):
        self.record_mode('manual')
        self.assert_asks('legion security $M')

    def test_security_reason_legion_with_command_substitution_asks(self):
        self.record_mode('manual')
        self.assert_asks('legion $(echo security) automatic')


class TighteningTest(SecurityGuardTest):
    def test_security_reason_loosening_under_manual_blocks(self):
        self.record_mode('manual')
        self.assert_blocked('legion security automatic')

    def test_security_reason_tightening_under_manual_allowed(self):
        self.record_mode('manual')
        self.assert_allowed('legion security manual')


class BlockWinsOverAskTest(SecurityGuardTest):
    def test_check_block_from_protected_write_beats_security_ask(self):
        self.record_mode('manual')
        result = self.run_hook('legion security $M; cp x "$LEGION_HOME/python"')
        err = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 2, err)
        self.assertIn('BLOCKED', err)
        self.assertNotIn(ASK, err)


if __name__ == '__main__':
    unittest.main()
