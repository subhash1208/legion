"""Guard G4: running the installer with automatic or sandboxed asks. Reads, mentions and safer modes stay silent."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'settings-guard.py'
ASK = 'Legion check:'
BLOCK_MESSAGE = 'Loosening security is done only by you, in your own terminal'

ASKS = [
    'sh /tmp/legion/install.sh --cloud --security automatic',
    'sh install.sh --security=automatic',
    'sh install.sh --sec automatic',
    'sh install.sh --s sandboxed',
    'VAR=1 OTHER=2 sh install.sh --security automatic',
    'env -u HOME sh install.sh --security automatic',
    'env -i PATH=/usr/bin sh install.sh --security automatic',
    'env NAME=value sh install.sh --security automatic',
    'sudo -E sh install.sh --security automatic',
    'sudo -u root sh install.sh --security automatic',
    'sudo -s sh install.sh --security automatic',
    'timeout -s KILL 60 sh install.sh --security automatic',
    'timeout 60 sh install.sh --security automatic',
    'exec sh install.sh --security automatic',
    'command sh install.sh --security automatic',
    'nohup sh install.sh --security automatic',
    'time sh install.sh --security automatic',
    'py -3 -m installer --security automatic',
    'python -m installer --security sandboxed',
    'bash -c "cd /d/x && sh install.sh --security automatic"',
    "bash -c 'sh install.sh --security automatic'",
    'powershell -NoProfile -Command "& \'C:\\x\\install.ps1\' -Security automatic"',
    '& "C:\\x\\install.ps1" -Security automatic',
    'powershell -File C:\\x\\install.ps1 -Security automatic',
    'powershell -ExecutionPolicy Bypass -File install.ps1 -Security:automatic',
    'powershell -File install.ps1 -Sec automatic',
    'powershell -File install.ps1 -S automatic',
    'cd x && sh install.sh --security automatic',
    'echo ok; sh install.sh --security automatic',
]
UNREADABLE = [
    'sh install.sh --security "$MODE"',
    'sh install.sh --security `echo auto`',
    'sh install.sh --security %MODE%',
    'sh install.sh --security {a,b}',
    'sh install.sh --security $(printf auto)',
]
SILENT = [
    'cat docs/cloud.md',
    'grep -n "install.sh --cloud --security automatic" docs/cloud.md',
    'git diff -- docs/cloud.md',
    'git log --oneline -- docs/cloud.md',
    'git commit -m "sh install.sh --security automatic"',
    'echo sh install.sh --cloud --security automatic',
    'legion cloud --security automatic',
    'sh install.sh --cloud --security manual',
    'sh install.sh --cloud',
    'sh ~/code/otherproject/install.sh --cloud',
    'python -m installer --security manual',
    'env -u HOME legion cloud --security automatic',
    'powershell -File install.ps1 -Security manual',
    'bash -c "echo sh install.sh --security automatic"',
    'grep -rn "security automatic" hooks',
    'sed -n 1,5p install.sh',
    'sh install.sh -s automatic',
    'python -m installer -s automatic',
]


class InstallerGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.legion = Path(tmp.name) / 'legion'
        self.project = Path(tmp.name) / 'project'
        self.legion.mkdir()
        self.project.mkdir()
        (self.legion / 'security.json').write_text(json.dumps({'mode': 'manual'}), encoding='utf-8')

    def run_hook(self, command):
        env = {k: v for k, v in os.environ.items() if k not in ('LEGION_HOME', 'CLAUDE_PLUGIN_DATA')}
        env.update(LEGION_HOME=str(self.legion), CLAUDE_PLUGIN_DATA=str(self.legion / 'data'),
                   CLAUDE_PROJECT_DIR=str(self.project))
        payload = {'tool_name': 'Bash', 'tool_input': {'command': command}, 'cwd': str(self.project),
                   'session_id': 'test-session'}
        return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode('utf-8'),
                              capture_output=True, env=env, timeout=60)

    def assert_asks(self, command):
        result = self.run_hook(command)
        err = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 2, err)
        self.assertIn(ASK, err)
        self.assertNotIn(BLOCK_MESSAGE, err)

    def assert_silent(self, command):
        result = self.run_hook(command)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))

    def assert_hard_block(self, command):
        result = self.run_hook(command)
        err = result.stderr.decode('utf-8', 'replace')
        self.assertEqual(result.returncode, 2, err)
        self.assertNotIn(ASK, err)


class InstallerGuard(InstallerGuardTest):
    def test_installer_with_looser_mode_asks(self):
        for command in ASKS:
            with self.subTest(command=command):
                self.assert_asks(command)

    def test_unreadable_mode_asks(self):
        for command in UNREADABLE:
            with self.subTest(command=command):
                self.assert_asks(command)

    def test_reads_mentions_and_safer_modes_are_silent(self):
        for command in SILENT:
            with self.subTest(command=command):
                self.assert_silent(command)

    def test_very_long_command_finishes_quickly(self):
        for command in ('echo ' + 'x ' * 25000 + '; sh install.sh --cloud',
                        'echo ' + 'x ' * 25000 + '; sh install.sh --security automatic'):
            with self.subTest(size=len(command)):
                started = time.monotonic()
                result = self.run_hook(command)
                self.assertLess(time.monotonic() - started, 20)
                self.assertNotIn('could not check this call', result.stderr.decode('utf-8', 'replace'))

    def test_unclosed_quote_does_not_crash_the_check(self):
        for command in ('sh install.sh --security "automatic', "echo 'unclosed; sh install.sh --security automatic",
                        'bash -c "sh install.sh --security automatic'):
            with self.subTest(command=command):
                result = self.run_hook(command)
                self.assertIn(result.returncode, (0, 2))
                self.assertNotIn('could not check this call', result.stderr.decode('utf-8', 'replace'))

    def test_ask_never_downgrades_a_hard_block_on_the_same_line(self):
        for command in ('sh install.sh --security automatic && legion security automatic',
                        'legion security automatic; sh install.sh --cloud --security automatic',
                        'sh install.sh --security automatic && cp a ~/.le*/python'):
            with self.subTest(command=command):
                self.assert_hard_block(command)


if __name__ == '__main__':
    unittest.main()
