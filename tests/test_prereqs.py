"""Prerequisite check: versions, the hook-PATH check and platform detection. Fake programs only."""
import os, shutil, stat, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from installer import prereqs  # noqa: E402
from installer.runner import Result, Runner  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402

SH = shutil.which('sh')


class Fake(Runner):
    """Answers by program name; `sh` can optionally go to the real runner."""
    def __init__(self, answers, real_sh=False):
        self.answers, self.real_sh, self.calls = answers, real_sh, []

    def run(self, argv, *, changes=False, timeout=600, env=None):
        self.calls.append((argv, env))
        if self.real_sh and argv[0] == 'sh': return super().run(argv, timeout=timeout, env=env)
        return self.answers.get(argv[0], Result(127, '', 'not found'))


GOOD = {'git': Result(0, 'git version 2.50.1', ''), 'python3': Result(0, 'Python 3.13.1', ''),
        'node': Result(0, 'v24.3.0', ''), 'claude': Result(0, '2.1.334 (Claude Code)', ''),
        'sh': Result(0, 'Python 3.13.1', '')}


def ctx(run, env=None):
    return Context(Ui(True, False, out=lambda s: None), run, env or {}, Options())


def shim(folder: Path, name: str, version: str):
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    f.write_text(f'#!/bin/sh\necho "Python {version}"\n', newline='\n')
    f.chmod(f.stat().st_mode | stat.S_IEXEC)


class VersionTest(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(prereqs.parse_version('Python 3.13.14'), (3, 13, 14))
        self.assertEqual(prereqs.parse_version('v26.5.0'), (26, 5, 0))
        self.assertEqual(prereqs.parse_version('2.1.334 (Claude Code)'), (2, 1, 334))
        self.assertIsNone(prereqs.parse_version('nonsense'))

    def test_python_too_old_is_missing(self):
        got = prereqs.check(Fake({**GOOD, 'python3': Result(0, 'Python 3.9.7', '')}))
        self.assertIsNone(got['python'])

    def test_python_3_10_is_the_floor_and_present(self):
        self.assertEqual(prereqs.check(Fake({**GOOD, 'python3': Result(0, 'Python 3.10.0', '')}))['python'], (3, 10, 0))

    def test_store_stub_python_is_missing(self):
        stub = Result(9009, '', 'Python was not found; run without arguments to install from the Microsoft Store')
        got = prereqs.check(Fake({**GOOD, 'python3': stub, 'python': stub, 'py': stub}))
        self.assertIsNone(got['python'])

    def test_node_below_24_is_missing(self):
        self.assertIsNone(prereqs.check(Fake({**GOOD, 'node': Result(0, 'v22.1.0', '')}))['node'])
        self.assertEqual(prereqs.check(Fake(GOOD))['node'], (24, 3, 0))

    def test_mise_node_wins_over_an_older_one_first_on_path(self):
        # a Node installed for all users comes first on the Windows Path (seen on CI)
        fake = Fake({**GOOD, 'node': Result(0, 'v22.1.0', ''), 'mise': Result(0, '/m/node\n', ''),
                     '/m/node': Result(0, 'v24.1.0', '')})
        self.assertEqual(prereqs.find_node(fake), ('/m/node', (24, 1, 0)))
        self.assertEqual(prereqs.check(fake)['node'], (24, 1, 0))
        self.assertEqual(prereqs.find_node(Fake(GOOD)), ('node', (24, 3, 0)))  # no mise: node on PATH


class StepTest(unittest.TestCase):
    def test_all_present_is_already(self):
        self.assertEqual(prereqs.step_prereqs(ctx(Fake(GOOD))).status, Status.ALREADY)

    def test_missing_git_node_is_a_problem_with_how_to_fix(self):
        o = prereqs.step_prereqs(ctx(Fake({**GOOD, 'git': Result(127, '', ''), 'node': Result(0, 'v22.1.0', '')})))
        self.assertEqual(o.status, Status.FAILED)
        for s in ('Git', 'Node', 'install.ps1', 'install.sh'): self.assertIn(s, o.message)

    def test_missing_claude_is_a_problem_with_how_to_fix(self):
        run = Fake({k: v for k, v in GOOD.items() if k != 'claude'})
        o = prereqs.step_prereqs(ctx(run))
        self.assertEqual(o.status, Status.FAILED)
        for s in ('install.ps1', 'install.sh', 'npm install -g @anthropic-ai/claude-code',
                  'https://code.claude.com/docs/en/setup'): self.assertIn(s, o.message)
        self.assertFalse([a for a, _ in run.calls if a[0] in ('npm', 'curl', 'bash', 'powershell')])  # installs nothing

    def test_hook_python_old_is_a_problem(self):
        o = prereqs.step_prereqs(ctx(Fake({**GOOD, 'sh': Result(0, 'Python 3.9.18', '')})))
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('3.10 or newer', o.message)
        self.assertIn('not on your PATH', o.message)
        self.assertIn('open a new terminal', o.message)

    def test_hook_python_310_plus_is_fine(self):
        # hooks/run.sh accepts 3.10+; a system 3.12 first on the Windows Path is fine (seen on CI)
        for v in ('Python 3.10.0', 'Python 3.12.10'):
            o = prereqs.step_prereqs(ctx(Fake({**GOOD, 'sh': Result(0, v, '')})))
            self.assertEqual(o.status, Status.ALREADY, v)

    def test_no_pipe_to_shell_anywhere(self):
        text = (ROOT / 'installer' / 'prereqs.py').read_text(encoding='utf-8')
        for bad in ('| sh', '| iex', 'shell=True'): self.assertNotIn(bad, text)


@unittest.skipUnless(SH, 'no sh on this machine')
class HookPythonTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.shims, self.other = self.tmp / 'shims', self.tmp / 'other'
        shim(self.shims, 'python3', '3.13.1')
        shim(self.other, 'python3', '3.9.2')
        self.shdir = str(Path(SH).parent)

    def env(self, *folders, **extra):
        return {'PATH': os.pathsep.join([*map(str, folders), self.shdir]), 'HOME': str(self.tmp),
                'SYSTEMROOT': os.environ.get('SYSTEMROOT', ''), 'MISE_SHELL': 'bash', 'BASH_ENV': '/nope', **extra}

    def test_hook_python_uses_clean_env_and_fake_shims(self):
        env = self.env(self.shims, self.other)
        run = Fake({}, real_sh=True)
        self.assertEqual(prereqs.hook_python(run, env), (3, 13, 1))
        passed = run.calls[0][1]
        self.assertEqual(passed['PATH'], env['PATH'])
        self.assertFalse([k for k in passed if k.startswith('MISE_') or k == 'BASH_ENV'])

    def test_hook_python_without_shims_on_path_is_problem(self):
        env = self.env(self.other)
        self.assertEqual(prereqs.hook_python(Fake({}, real_sh=True), env), (3, 9, 2))
        o = prereqs.step_prereqs(ctx(Fake(GOOD, real_sh=True), env))
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('not on your PATH', o.message)
        self.assertIn('3.9', o.message)


class PlatformTest(unittest.TestCase):
    def test_each_kind(self):
        pk = prereqs.platform_kind
        self.assertEqual(pk({}, system='Windows'), 'windows')
        self.assertEqual(pk({}, system='Darwin'), 'macos')
        self.assertEqual(pk({}, 'Linux version 6.1 generic', 'Linux'), 'linux')
        self.assertEqual(pk({}, 'Linux version 5.15.0-microsoft-standard-WSL2', 'Linux'), 'wsl2')
        self.assertEqual(pk({'WSL_INTEROP': '/run/WSL/1_interop'}, 'Linux version 6.1', 'Linux'), 'wsl2')

    def test_wsl1_is_linux(self):
        self.assertEqual(prereqs.platform_kind({}, 'Linux version 4.4.0-19041-Microsoft', 'Linux'), 'linux')


if __name__ == '__main__':
    unittest.main()
