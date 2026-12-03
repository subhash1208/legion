"""hooks/run.sh finds a working Python. Without one, guards block (exit 2) and context hooks stay silent (exit 0)."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'hooks' / 'run.sh'
SH = shutil.which('sh')
PAYLOAD = json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'git push --force origin main'}, 'cwd': '.'})


@unittest.skipUnless(SH, 'needs sh')
class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.legion = tempfile.mkdtemp()  # an empty LEGION_HOME, so the real ~/.legion pin is never read
        self.addCleanup(shutil.rmtree, self.legion, True)

    def run_hook(self, hook, path=None, cwd=None):
        env = {**os.environ, 'CLAUDE_PROJECT_DIR': str(ROOT), 'LEGION_HOME': Path(self.legion).as_posix()}
        if path is not None:
            env['PATH'] = path
        return subprocess.run([SH, str(RUN), hook], input=PAYLOAD.encode(), capture_output=True, env=env, timeout=60,
                              cwd=cwd)

    def stub(self, folder, name, exits_on_probe, marker=None):
        """A fake Python: the -c probe exits with exits_on_probe, anything else is a hook run (marker, exit 2)."""
        body = f'#!/bin/sh\ncase $1 in -c) exit {exits_on_probe};; esac\n'
        if marker: body += f'echo ran > "{Path(marker).as_posix()}"\n'
        path = Path(folder) / name
        path.write_text(body + 'exit 2\n', newline='\n')
        path.chmod(0o755)
        return path

    def pin(self, text):
        (Path(self.legion) / 'python').write_text(text + '\n', newline='\n')

    def no_python_path(self, empty):
        # only sh on PATH: on Linux and macOS its folder (/usr/bin) also holds python3, so link sh alone
        if os.name == 'nt': return empty + os.pathsep + os.path.dirname(SH)  # Git's sh folder has no Python
        os.symlink(SH, os.path.join(empty, 'sh'))
        return empty

    def test_guard_runs_with_python(self):
        result = self.run_hook('safety-guard')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'force push', result.stderr)

    def test_guard_blocks_without_python(self):
        with tempfile.TemporaryDirectory() as empty:
            result = self.run_hook('safety-guard', path=self.no_python_path(empty))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'Python', result.stderr)

    def test_guard_blocks_when_only_python_3_12_is_found(self):
        with tempfile.TemporaryDirectory() as empty:
            path = self.no_python_path(empty)
            # a stub that reads the floor from the probe: succeeds only for a (3, N) floor of 12 or less
            old = Path(empty) / 'python3'
            old.write_text('#!/bin/sh\ncase "$2" in *"(3, 13)"*) exit 1;; *"(3, 12)"*) exit 0;; esac\nexit 1\n', newline='\n')
            old.chmod(0o755)
            result = self.run_hook('safety-guard', path=path)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'Python 3.13+', result.stderr)

    def test_pin_is_used_before_path(self):
        marker = Path(self.legion) / 'ran'
        pinned = self.stub(self.legion, 'pinned-python', 0, marker)
        self.pin(pinned.as_posix())
        result = self.run_hook('safety-guard')  # PATH holds a real, working Python too
        self.assertEqual(result.returncode, 2)
        self.assertTrue(marker.exists(), result.stderr)
        self.assertNotIn(b'force push', result.stderr)

    def test_relative_pin_is_ignored(self):
        with tempfile.TemporaryDirectory() as cwd:
            marker = Path(cwd) / 'ran'
            self.stub(cwd, 'rel-python', 0, marker)
            self.pin('./rel-python')
            result = self.run_hook('safety-guard', cwd=cwd)
            self.assertFalse(marker.exists())
        self.assertIn(b'force push', result.stderr)  # PATH Python ran the real guard

    def test_missing_or_old_pin_falls_back_to_path(self):
        self.pin(Path(self.legion, 'nowhere', 'python').as_posix())
        self.assertIn(b'force push', self.run_hook('safety-guard').stderr)
        marker = Path(self.legion) / 'ran'
        self.pin(self.stub(self.legion, 'old-python', 1, marker).as_posix())  # probe fails: too old
        result = self.run_hook('safety-guard')
        self.assertFalse(marker.exists())
        self.assertIn(b'force push', result.stderr)

    def test_context_hook_silent_without_python(self):
        with tempfile.TemporaryDirectory() as empty:
            result = self.run_hook('session-rules', path=self.no_python_path(empty))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unknown_hook_blocks(self):
        self.assertEqual(self.run_hook('../../evil').returncode, 2)


if __name__ == '__main__':
    unittest.main()
