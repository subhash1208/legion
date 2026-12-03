"""The plugin's bin/legion runs the legion command with the plugin folder on PYTHONPATH."""
import os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = shutil.which('sh')


class BinLegion(unittest.TestCase):
    def test_cmd_has_the_same_call(self):
        text = (ROOT / 'bin' / 'legion.cmd').read_text(encoding='utf-8')
        self.assertIn('-P -B -m installer.legion_cli %*', text)
        self.assertEqual((ROOT / 'bin' / 'legion').read_text(encoding='utf-8').count('-P -B -m installer.legion_cli'), 2)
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


if __name__ == '__main__':
    unittest.main()
