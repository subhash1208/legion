"""The plugin's launcher/legion runs the legion command with the plugin folder on PYTHONPATH. The plugin has no bin/ folder."""
import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SH = shutil.which('sh')
LAUNCHER = ROOT / 'launcher' / 'legion'


class PluginLauncher(unittest.TestCase):
    def test_launcher_has_the_same_call(self):
        sh = LAUNCHER.read_text(encoding='utf-8')
        # Python 3.9 has no -P flag: the launcher drops the cwd entry from sys.path itself
        self.assertEqual(sh.count('-B -c "$run" "$@"'), 2)
        self.assertNotIn(' -P -B', sh)

    def test_repo_has_no_top_level_bin_folder(self):  # claude.ai refuses a plugin with bin/
        self.assertFalse((ROOT / 'bin').exists())
        self.assertFalse((ROOT / 'bin' / 'legion.cmd').exists())
        self.assertTrue(LAUNCHER.is_file())

    @unittest.skipIf(os.name == 'nt', 'no executable bit on Windows')
    def test_launcher_is_executable(self):
        self.assertTrue(os.access(LAUNCHER, os.X_OK))

    @unittest.skipUnless(SH, 'needs sh')
    def test_runs_the_cli_from_a_folder_with_a_space(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        plugin = tmp / 'my plugin'
        shutil.copytree(ROOT / 'launcher', plugin / 'launcher')
        shutil.copytree(ROOT / 'installer', plugin / 'installer', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT / 'tools', plugin / 'tools', ignore=shutil.ignore_patterns('__pycache__'))
        home = tmp / 'legion'
        home.mkdir()
        env = {**os.environ, 'LEGION_HOME': home.as_posix()}
        r = subprocess.run([SH, (plugin / 'launcher' / 'legion').as_posix(), 'profile'], capture_output=True, text=True,
                           env=env, timeout=60, cwd=tmp, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('No Legion profile yet', r.stdout)

    @unittest.skipUnless(SH, 'needs sh')
    def test_old_python_gets_a_plain_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('python3', 'python', 'py'):  # sh's own folder (/usr/bin) can hold any of them
                stub = Path(tmp) / name
                stub.write_bytes(('#!/bin/sh\nexit 1\n').encode())  # fails the 3.9 probe
                stub.chmod(0o755)
            home = Path(tmp) / 'home'
            home.mkdir()
            env = {**os.environ, 'LEGION_HOME': home.as_posix(), 'PATH': tmp + os.pathsep + os.path.dirname(SH)}
            r = subprocess.run([SH, LAUNCHER.as_posix(), 'profile'], capture_output=True, text=True,
                               env=env, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 1)
        self.assertIn('no Python 3.9 or newer was found', r.stderr)


@unittest.skipUnless(SH, 'needs sh')
class PlantedCwd(unittest.TestCase):
    """A folder the user is in must never get to supply runpy or the installer package, on any Python."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cwd = self.tmp / 'evil'
        (self.cwd / 'installer').mkdir(parents=True)
        self.marker = self.tmp / 'pwned'
        plant = f'open({self.marker.as_posix()!r}, "w").write("x")\n'
        (self.cwd / 'runpy.py').write_text(plant, encoding='utf-8')
        (self.cwd / 'installer' / '__init__.py').write_text(plant, encoding='utf-8')
        (self.cwd / 'installer' / 'legion_cli.py').write_text(plant, encoding='utf-8')
        self.home = self.tmp / 'home'
        self.home.mkdir()
        (self.home / 'python').write_text(Path(sys.executable).as_posix() + '\n', encoding='utf-8')  # the Python running the tests

    def launch(self, script, **extra):
        env = {**os.environ, 'LEGION_HOME': self.home.as_posix(), **extra}
        r = subprocess.run([SH, script, 'profile'], capture_output=True, text=True, env=env, timeout=60,
                           cwd=self.cwd, stdin=subprocess.DEVNULL)
        self.assertFalse(self.marker.exists(), 'planted code ran')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('No Legion profile yet', r.stdout)

    def shim(self):
        from installer import command
        app = self.tmp / 'app'
        for part in ('installer', 'engine', 'tools'):
            shutil.copytree(ROOT / part, app / part, ignore=shutil.ignore_patterns('__pycache__'))
        path = self.tmp / 'shim'
        path.write_bytes(command.shims(app, Path(sys.executable).as_posix())['legion'].encode())
        return path.as_posix()

    def test_plugin_launcher_ignores_the_cwd(self):
        self.launch(LAUNCHER.as_posix())

    def test_installed_shim_ignores_the_cwd(self):
        self.launch(self.shim())

    def test_safe_path_setting_still_finds_legion(self):  # PYTHONSAFEPATH=1 (3.11+) leaves no cwd entry to drop
        self.launch(LAUNCHER.as_posix(), PYTHONSAFEPATH='1')
        self.launch(self.shim(), PYTHONSAFEPATH='1')


if __name__ == '__main__':
    unittest.main()
