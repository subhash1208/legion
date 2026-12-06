"""The plugin's bin/legion runs the legion command with the plugin folder on PYTHONPATH."""
import os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = shutil.which('sh')


class BinLegion(unittest.TestCase):
    def test_cmd_has_the_same_call(self):
        text = (ROOT / 'bin' / 'legion.cmd').read_text(encoding='utf-8')
        sh = (ROOT / 'bin' / 'legion').read_text(encoding='utf-8')
        # Python 3.9 has no -P flag: both launchers drop the cwd entry from sys.path themselves
        self.assertIn('-B -c "import runpy, sys; sys.path.pop(0); runpy.run_module(', text)
        self.assertIn('-B -c "$run" "$@"', sh)
        self.assertEqual(sh.count('-B -c "$run" "$@"'), 2)
        self.assertNotIn(' -P -B', text + sh)
        self.assertIn('PYTHONPATH=%~dp0..', text)

    @unittest.skipUnless(SH, 'needs sh')
    def test_runs_the_cli_from_a_folder_with_a_space(self):
        tmp = Path(tempfile.mkdtemp())
        plugin = tmp / 'my plugin'
        shutil.copytree(ROOT / 'bin', plugin / 'bin')
        shutil.copytree(ROOT / 'installer', plugin / 'installer', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT / 'tools', plugin / 'tools', ignore=shutil.ignore_patterns('__pycache__'))
        home = tmp / 'legion'
        home.mkdir()
        env = {**os.environ, 'LEGION_HOME': home.as_posix()}
        r = subprocess.run([SH, (plugin / 'bin' / 'legion').as_posix(), 'profile'], capture_output=True, text=True,
                           env=env, timeout=60, cwd=tmp, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('No Legion profile yet', r.stdout)

    @unittest.skipUnless(SH, 'needs sh')
    def test_old_python_gets_a_plain_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / 'python3'
            stub.write_bytes(('#!/bin/sh\nexit 1\n').encode())  # fails the 3.9 probe
            stub.chmod(0o755)
            home = Path(tmp) / 'home'
            home.mkdir()
            env = {**os.environ, 'LEGION_HOME': home.as_posix(), 'PATH': tmp + os.pathsep + os.path.dirname(SH)}
            r = subprocess.run([SH, (ROOT / 'bin' / 'legion').as_posix(), 'profile'], capture_output=True, text=True,
                               env=env, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 1)
        self.assertIn('no Python 3.9 or newer was found', r.stderr)


if __name__ == '__main__':
    unittest.main()
