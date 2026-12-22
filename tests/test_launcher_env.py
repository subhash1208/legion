"""hooks/session-rules.py writes the `legion` shell function to CLAUDE_ENV_FILE when only the plugin is installed."""
import ast, json, os, random, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from installer.command import SCRIPT_MARK  # noqa: E402

HOOK = ROOT / 'hooks' / 'session-rules.py'
SH = shutil.which('sh')
PARTS = ('hooks', 'rules', 'installer', 'engine', 'tools', 'routing', 'agent-templates', '.claude-plugin', 'lifecycle', 'launcher')
CORE = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')


def line_for(root):
    """The function line the hook writes for a plugin at `root`: the launcher path in single quotes, with ' escaped for sh."""
    posix = (root / 'launcher' / 'legion').as_posix().replace("'", "'\\''")
    return f"legion() {{ sh '{posix}' \"$@\"; }}"


def line_for_script(path):
    """The function line for the installer's sh shim at `path`."""
    posix = path.as_posix().replace("'", "'\\''")
    return f"legion() {{ sh '{posix}' \"$@\"; }}"


def launcher_env_for(root, env):
    """Runs the hook's launcher_env() alone, with ROOT set to `root`, so a path with odd characters can be tried.
    Returns what launcher_env says: True when Claude needs the function."""
    tree = ast.parse(HOOK.read_text(encoding='utf-8'))
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'launcher_env']
    ns = {'ROOT': root, 'sys': sys, 'Path': Path}
    exec(compile(ast.Module(body=fns, type_ignores=[]), str(HOOK), 'exec'), ns)
    return ns['launcher_env'](env)


class LauncherEnvUnit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.target, self.bin = self.tmp / 'env.sh', self.tmp / 'bin'  # an empty bin folder: no installer command

    def env(self, **extra):
        return {'CLAUDE_ENV_FILE': str(self.target), 'LEGION_BIN': str(self.bin), **extra}

    def write(self, text):
        with self.target.open('w', encoding='utf-8', newline='') as fh:  # no newline translation: CRLF stays CRLF
            fh.write(text)

    def raw(self):
        return self.target.read_bytes().decode('utf-8')  # the bytes as written: read_text would hide a CRLF

    def test_writes_the_function_once_when_only_the_plugin_is_installed(self):
        launcher_env_for(ROOT, self.env())
        launcher_env_for(ROOT, self.env())
        self.assertEqual(self.raw(), line_for(ROOT) + '\n')

    def test_running_again_never_adds_a_second_line(self):  # seeded random prefixes: a property over many files
        rng = random.Random(20261222)
        alphabet = 'abc =$"\'\n\t\\#()xyz'
        for case in range(120):
            prefix = ''.join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
            if line_for(ROOT) in prefix.splitlines():
                continue
            self.write(prefix)
            calls = rng.randint(1, 3)
            for _ in range(calls):
                launcher_env_for(ROOT, self.env())
            kept = prefix if not prefix or prefix.endswith('\n') else prefix + '\n'
            with self.subTest(case=case, prefix=prefix):
                self.assertEqual(self.raw(), kept + line_for(ROOT) + '\n')

    def test_existing_lines_are_kept_before_the_function(self):
        self.write('export A=1\nalias ll="ls -l"\n')
        launcher_env_for(ROOT, self.env())
        self.assertEqual(self.raw(), 'export A=1\nalias ll="ls -l"\n' + line_for(ROOT) + '\n')

    def test_file_without_a_final_newline_gets_one_before_the_function(self):
        self.write('export A=1')
        launcher_env_for(ROOT, self.env())
        self.assertEqual(self.raw(), 'export A=1\n' + line_for(ROOT) + '\n')

    def test_crlf_file_with_the_function_is_not_written_again(self):
        self.write(line_for(ROOT) + '\r\n')
        launcher_env_for(ROOT, self.env())
        self.assertEqual(self.target.read_bytes(), (line_for(ROOT) + '\r\n').encode('utf-8'))

    def test_creates_the_file_when_it_is_missing(self):
        launcher_env_for(ROOT, self.env())
        self.assertEqual(self.raw(), line_for(ROOT) + '\n')

    def test_plugin_path_with_a_space_and_a_single_quote_is_escaped(self):
        root = self.tmp / "it's a plugin"
        launcher_env_for(root, self.env())
        self.assertEqual(self.raw(), line_for(root) + '\n')
        self.assertIn("it'\\''s a plugin", self.raw())

    def shim(self):
        """The installer's commands in the temp bin folder: the sh shim, and legion.cmd where Windows finds it on PATH."""
        self.bin.mkdir(exist_ok=True)
        for name in ('legion', 'legion.cmd'):
            (self.bin / name).write_text(f'#!/bin/sh\n# {SCRIPT_MARK}\n', encoding='utf-8')
            (self.bin / name).chmod(0o755)
        return self.bin / 'legion'

    def test_writes_nothing_when_the_installer_command_is_on_path(self):
        self.shim()
        self.assertFalse(launcher_env_for(ROOT, self.env(PATH=str(self.bin))))
        self.assertFalse(self.target.exists())

    def test_installer_command_off_path_gets_a_function_calling_its_shim(self):
        shim = self.shim()
        self.assertTrue(launcher_env_for(ROOT, self.env(PATH=str(self.tmp / 'empty'))))
        self.assertEqual(self.raw(), line_for_script(shim) + '\n')

    def test_installer_command_on_path_appends_unset_after_an_older_plugin_line(self):
        self.shim()
        self.write('export A=1\r\n' + line_for(ROOT) + '\nalias x=y')
        launcher_env_for(ROOT, self.env(PATH=str(self.bin)))
        self.assertEqual(self.raw(), 'export A=1\r\n' + line_for(ROOT) + '\nalias x=y\nunset -f legion\n')

    def test_switching_from_the_plugin_launcher_to_the_installer_shim_appends_and_keeps_other_lines(self):
        shim = self.shim()
        self.write('export B=2\r\n\u00e9 caf\u00e9\n' + line_for(ROOT) + '\n')
        launcher_env_for(ROOT, self.env(PATH=str(self.tmp / 'empty')))
        self.assertEqual(self.raw(), 'export B=2\r\n\u00e9 caf\u00e9\n' + line_for(ROOT) + '\n' + line_for_script(shim) + '\n')

    def test_a_second_start_after_a_switch_appends_nothing(self):
        self.shim()
        launcher_env_for(ROOT, self.env(PATH=str(self.tmp / 'empty')))
        before = self.target.read_bytes()
        launcher_env_for(ROOT, self.env(PATH=str(self.tmp / 'empty')))
        self.assertEqual(self.target.read_bytes(), before)

    def test_a_line_another_plugin_appends_during_our_run_survives(self):
        class Racing:  # another plugin appends its line between our read and our append
            def __init__(self, target):
                self.path = Path(target)

            def exists(self):
                return self.path.exists()

            def read_bytes(self):
                data = self.path.read_bytes()
                with self.path.open('ab') as fh:
                    fh.write(b'export OTHER=1\n')
                return data

            def open(self, mode):
                return self.path.open(mode)
        self.write('export A=1\n')
        ns = {'ROOT': ROOT, 'sys': sys, 'Path': Racing}
        tree = ast.parse(HOOK.read_text(encoding='utf-8'))
        fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'launcher_env']
        exec(compile(ast.Module(body=fns, type_ignores=[]), str(HOOK), 'exec'), ns)
        ns['launcher_env'](self.env(PATH=str(self.tmp / 'empty')))
        self.assertEqual(self.raw(), 'export A=1\nexport OTHER=1\n' + line_for(ROOT) + '\n')

    def test_unchanged_content_is_not_written_again(self):
        self.write(line_for(ROOT) + '\n')
        stamp = 1_000_000_000 * 10**9  # an old modification time: a write would move it
        os.utime(self.target, ns=(stamp, stamp))
        launcher_env_for(ROOT, self.env())
        self.assertEqual(self.target.stat().st_mtime_ns, stamp)

    def test_writes_nothing_and_fails_nothing_without_an_env_file(self):
        launcher_env_for(ROOT, {'LEGION_BIN': str(self.bin)})
        self.assertFalse(self.target.exists())


@unittest.skipUnless(SH, 'needs sh')
class LauncherEnvSwitches(unittest.TestCase):
    """After each switch, sourcing the env file with sh runs the command the switch should leave in place."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.target, self.bin, self.pathdir = self.tmp / 'env.sh', self.tmp / 'bin', self.tmp / 'onpath'
        self.plugin = self.tmp / 'plugin'
        (self.plugin / 'launcher').mkdir(parents=True)
        (self.plugin / 'launcher' / 'legion').write_text('echo PLUGIN "$@"\n', encoding='utf-8')
        self.bin.mkdir()
        self.pathdir.mkdir()
        self.env_path = os.path.dirname(SH)

    def mark(self, folder, body):
        """A command the installer would write, with its mark (for the sh shim) and a .cmd form for Windows PATH lookup."""
        for name in ('legion', 'legion.cmd'):
            (folder / name).write_text(f'#!/bin/sh\n# {SCRIPT_MARK}\n{body}\n', encoding='utf-8')
            (folder / name).chmod(0o755)

    def run_legion(self, path):
        r = subprocess.run([SH, '-c', '. "$ENVF"; legion'], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                           env={'ENVF': self.target.as_posix(), 'PATH': path})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_plugin_then_installer_off_path_then_installer_on_path(self):
        env = {'CLAUDE_ENV_FILE': str(self.target), 'LEGION_BIN': str(self.bin)}
        launcher_env_for(self.plugin, {**env, 'PATH': self.env_path})
        self.assertEqual(self.run_legion(self.env_path), 'PLUGIN')
        self.mark(self.bin, 'echo INSTALLER-FUNCTION "$@"')
        self.assertTrue(launcher_env_for(self.plugin, {**env, 'PATH': self.env_path}))
        self.assertEqual(self.run_legion(self.env_path), 'INSTALLER-FUNCTION')
        self.mark(self.pathdir, 'echo ON-PATH "$@"')
        self.assertFalse(launcher_env_for(self.plugin, {**env, 'PATH': f'{self.pathdir}{os.pathsep}{self.env_path}'}))
        self.assertEqual(self.run_legion(f'{self.pathdir}{os.pathsep}{self.env_path}'), 'ON-PATH')


@unittest.skipUnless(SH, 'needs sh')
class LauncherEnvEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp()).resolve()  # the hook resolves its own folder; the expected line must use the same spelling
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.plugin = cls.tmp / "it's a plugin"  # a folder with a space and a single quote, as the path Claude sees
        for part in PARTS:
            src = ROOT / part
            if src.is_dir():
                shutil.copytree(src, cls.plugin / part, ignore=shutil.ignore_patterns('__pycache__'))
            else:
                (cls.plugin / part).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, cls.plugin / part)

    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        self.envfile, self.home = self.work / 'env.sh', self.work / 'legion'
        self.home.mkdir()
        (self.home / 'python').write_text(Path(sys.executable).as_posix() + '\n', encoding='utf-8')  # the Python running the tests
        self.cwd = self.work / 'evil'
        self.cwd.mkdir()
        self.marker = self.work / 'pwned'
        plant = f'open({self.marker.as_posix()!r}, "w").write("x")\n'
        (self.cwd / 'runpy.py').write_text(plant, encoding='utf-8')

    def hook(self, env_file=None):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_REMOTE', 'CLAUDE_ENV_FILE')}
        env.update({'LEGION_HOME': str(self.home), 'LEGION_BIN': str(self.work / 'bin'), 'CLAUDE_CONFIG_DIR': str(self.work / 'claude'),
                    'CLAUDE_PROJECT_DIR': str(self.work / 'project'), 'LEGION_NO_UPDATE_CHECK': '1',
                    'PATH': str(self.work / 'no-path')})  # a real `legion` on the developer's PATH must not count
        if env_file is not None:
            env['CLAUDE_ENV_FILE'] = str(env_file)
        r = subprocess.run([sys.executable, str(self.plugin / 'hooks' / 'session-rules.py')], input=b'{}', capture_output=True,
                           timeout=120, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)['hookSpecificOutput']['additionalContext'] if r.stdout else ''

    def test_written_function_runs_legion_profile_from_a_planted_cwd(self):
        text = self.hook(self.envfile)
        self.assertTrue(text.startswith(CORE))
        self.assertEqual(self.envfile.read_bytes().decode('utf-8'), line_for(self.plugin) + '\n')
        r = subprocess.run([SH, '-c', '. "$ENVF" && legion profile'], capture_output=True, text=True, timeout=120,
                           cwd=self.cwd, stdin=subprocess.DEVNULL,
                           env={**os.environ, 'ENVF': self.envfile.as_posix(), 'LEGION_HOME': self.home.as_posix()})
        self.assertFalse(self.marker.exists(), 'planted code ran')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('No Legion profile yet', r.stdout)

    def test_a_second_session_start_does_not_add_the_line_again(self):
        self.hook(self.envfile)
        self.hook(self.envfile)
        self.assertEqual(self.envfile.read_bytes().decode('utf-8').count('legion() {'), 1)

    def test_a_directory_as_the_env_file_keeps_the_rules_text(self):
        text = self.hook(self.work)  # a folder cannot be appended to
        self.assertTrue(text.startswith(CORE))

    def test_a_missing_folder_for_the_env_file_keeps_the_rules_text(self):
        text = self.hook(self.work / 'no' / 'such' / 'env.sh')
        self.assertTrue(text.startswith(CORE))

    def test_function_calls_the_installer_shim_when_the_command_is_off_path(self):
        from installer import command
        app, bins = self.work / 'app', self.work / 'bin'  # LEGION_BIN is bin/, which is not on PATH
        for part in ('installer', 'engine', 'tools'):
            shutil.copytree(ROOT / part, app / part, ignore=shutil.ignore_patterns('__pycache__'))
        bins.mkdir()
        shim = bins / 'legion'
        shim.write_bytes(command.shims(app, Path(sys.executable).as_posix())['legion'].encode('utf-8'))
        shim.chmod(0o755)
        (bins / 'legion.cmd').write_text(f'rem {command.SCRIPT_MARK}\r\n', encoding='utf-8')
        self.hook(self.envfile)
        self.assertEqual(self.envfile.read_bytes().decode('utf-8'), line_for_script(shim) + '\n')
        r = subprocess.run([SH, '-c', '. "$ENVF" && legion profile'], capture_output=True, text=True, timeout=120,
                           cwd=self.cwd, stdin=subprocess.DEVNULL, env={**os.environ, 'ENVF': self.envfile.as_posix(), 'LEGION_HOME': self.home.as_posix()})
        self.assertFalse(self.marker.exists(), 'planted code ran')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('No Legion profile yet', r.stdout)


if __name__ == '__main__':
    unittest.main()
