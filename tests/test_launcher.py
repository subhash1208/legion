"""hooks/run.sh finds a working Python. Without one, guards block (exit 2) and context hooks stay silent (exit 0)."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'hooks' / 'run.sh'
SH = shutil.which('sh')
PAYLOAD = json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'git push --force origin main'}, 'cwd': '.'})


@unittest.skipUnless(SH, 'needs sh')
class LauncherTest(unittest.TestCase):
    def run_hook(self, hook, path=None):
        env = {**os.environ, 'CLAUDE_PROJECT_DIR': str(ROOT)}
        if path is not None:
            env['PATH'] = path
        return subprocess.run([SH, str(RUN), hook], input=PAYLOAD.encode(), capture_output=True, env=env, timeout=60)

    def test_guard_runs_with_python(self):
        result = self.run_hook('safety-guard')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'force push', result.stderr)

    def test_guard_blocks_without_python(self):
        with tempfile.TemporaryDirectory() as empty:
            result = self.run_hook('safety-guard', path=empty + os.pathsep + os.path.dirname(SH))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'Python', result.stderr)

    def test_context_hook_silent_without_python(self):
        with tempfile.TemporaryDirectory() as empty:
            result = self.run_hook('session-rules', path=empty + os.pathsep + os.path.dirname(SH))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unknown_hook_blocks(self):
        self.assertEqual(self.run_hook('../../evil').returncode, 2)


if __name__ == '__main__':
    unittest.main()
