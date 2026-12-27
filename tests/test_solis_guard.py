"""G4: every block or ask on `legion ...` holds for `solis ...` and the reverse; only `solis run` and `legion run` are exempt. In process."""
import importlib.util, os, tempfile, unittest
from pathlib import Path
from unittest import mock

from transcript_support import ROOT

import _hooklib
from engine import approvals

with mock.patch.object(_hooklib, 'run_guard'):  # the hook runs on import otherwise
    _spec = importlib.util.spec_from_file_location('settings_guard_solis', ROOT / 'hooks' / 'settings-guard.py')
    guard = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(guard)

# {c} is the terminal command; folder and module names stay `solis`
STOPPED = (
    '{c} security automatic', '{c} security sandboxed', '{c}.cmd  security  automatic', 'env -u CLAUDECODE {c} security automatic',
    'script -qc "{c} security automatic" /dev/null', '{c} security automatic --project .', '{c} security $MODE',
    '{c} security $(echo automatic)', '{c} security ${{M:-automatic}}', '{c} security {{automatic,manual}}',
    '{c} $(echo security) automatic', 'bash -c "{c} security automatic"', '~/.local/bin/{c} security automatic',
    '{c} update', '{c} update --force', '{c}.cmd update', '~/.local/bin/{c} update', r'C:\tools\bin\{c}.cmd update',
    '& "C:/x y/{c}.cmd" update', 'env -u CLAUDECODE {c} update', 'timeout 600 {c} update', 'cd x && {c} update', 'a; {c} update',
    'a | {c} update', 'git status & {c} update', 'for i in 1; do {c} update; done', 'if true; then {c} update; fi',
    '({c} update)', 'echo $({c} update)', 'echo "`{c} update`"', '{c} update 2>&1 | tee log', 'bash -c "{c} update"',
    "sh -c 'cd x; {c} update'", 'cmd /c {c} update', 'powershell -Command {c} update', 'echo y | {c} update',
    'eval "{c} update"', 'xargs {c} update', 'Start-Process {c} -ArgumentList update', 'start {c} update', 'iex "{c} update"',
    r'find . -exec {c} update \;', 'echo {c} update | sh', '{c} update --force # --help', '{c} `\nupdate', '{c} \\\nupdate',
    'echo x > ~/.local/bin/{c}', 'rm ~/.local/bin/{c}.cmd', 'cp a ~/.local/bin/{c}',
    'rm -r ~/.claude/plugins/cache/solis/{c}', 'echo x > ~/.claude/plugins/cache/solis/{c}/0.9.0/hooks/hooks.json',
)
SILENT = (
    '{c} update --help', '{c} update -h', 'echo {c} update', 'echo "run {c} update"', "echo '$({c} update)'",
    'grep -r "{c} update" docs', 'git log --grep="{c} update"', 'git commit -m "{c} update"', '# {c} update', '{c} updates',
    '{c} update-check', '{c} profile', 'claude plugin update {c}@legion', '{c} security manual', '{c} security', '{c} apply',
    '{c} security rules', '{c} uninstall', '{c} cloud --security automatic', 'cat ~/.claude-notes/{c}', '{c} run status',
)


class Home(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'home'
        self.cwd = self.home / 'work'
        self.cwd.mkdir(parents=True)
        patcher = mock.patch.dict(os.environ, {'HOME': str(self.home), 'USERPROFILE': str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('SOLIS_HOME', 'SOLIS_BIN', 'CLAUDE_PLUGIN_ROOT', 'CLAUDE_CONFIG_DIR'):
            os.environ.pop(name, None)

    def check(self, command, tool='Bash'):
        return guard.check(tool, {'command': command}, {'cwd': str(self.cwd)})

    def outcome(self, command, tool='Bash'):
        found = self.check(command, tool)
        return None if found is None else (type(found).__name__, str(found))


class Parity(Home):
    def both(self, template, tool='Bash', upper=False):
        return [self.outcome(template.format(c=c.upper() if upper else c), tool) for c in ('legion', 'solis')]

    def test_every_stopped_form_stops_the_same_way(self):
        for tool in ('Bash', 'PowerShell'):
            for template in STOPPED:
                with self.subTest(tool=tool, template=template):
                    old, new = self.both(template, tool)
                    if tool == 'Bash': self.assertIsNotNone(old)
                    self.assertEqual(new, old)

    def test_upper_case(self):
        for template in ('{c}.CMD update', '{c} update', '{c} security automatic'):
            old, new = self.both(template, upper=True)
            self.assertIsNotNone(old, template)
            self.assertEqual(new, old, template)

    def test_names_split_by_quotes_or_escapes(self):
        for command in ('s"o"lis security automatic', r'so\lis secu\rity automatic', "so'li's update"):
            self.assertIsNotNone(self.check(command), command)

    def test_every_silent_form_stays_the_same(self):
        for template in SILENT:
            with self.subTest(template=template):
                old, new = self.both(template)
                self.assertEqual(new, old)

    def test_shim_writes_with_the_file_tool(self):
        for name in ('legion', 'legion.cmd', 'solis', 'solis.cmd'):
            path = str(self.home / '.local' / 'bin' / name)
            self.assertIsNotNone(guard.check('Write', {'file_path': path}, {'cwd': str(self.cwd)}), name)
        other = str(self.home / '.local' / 'bin' / 'solis-x')
        self.assertIsNone(guard.check('Write', {'file_path': other}, {'cwd': str(self.cwd)}))

    def test_long_command_still_asks_about_the_update(self):
        for name in ('legion', 'solis'):
            self.assertIsInstance(self.check('echo ' + 'x ' * 3000 + f'; {name} update'), _hooklib.AskOnce, name)


class RunCommandsOfEitherName(unittest.TestCase):
    def test_run_of_either_name_is_exempt(self):
        for command in ('solis run status', 'legion run status', 'solis.cmd run status', 'legion_cli run status',
                        './solis run status', 'legion.cmd run status'):
            self.assertTrue(approvals.is_solis_run(command), command)

    def test_other_programs_are_not_exempt(self):
        for command in ('./x run status', 'solis-x run status', 'legion-other run status', 'xsolis run status',
                        './x run approve deploy --said "yes, terraform apply"'):
            self.assertFalse(approvals.is_solis_run(command), command)


class OtherDotSolisFolders(Home):
    """`.solis-anything` is not Solis's folder; `~/.solis` still is."""

    def places(self, folder):
        full = (self.home / folder).as_posix()
        return [f'echo x > ~/{folder}/a', f'echo x > $HOME/{folder}/a', f'echo x > "{full}/a"', f'rm -rf ~/{folder}',
                f'cd ~ && echo x > {folder}/a', f'cp a {full}/security.json']

    def test_both_default_folders_are_still_stopped(self):
        for folder in ('.solis', '.legion'):
            for command in self.places(folder):
                with self.subTest(command=command):
                    self.assertIsNotNone(self.check(command))

    def test_look_alike_folders_are_silent(self):
        for folder in ('.legion-other', '.legion-solis'):
            for command in self.places(folder):
                with self.subTest(command=command):
                    self.assertIsNone(self.check(command))

    def test_file_tool_on_a_look_alike_folder_is_silent(self):
        for folder, stopped in (('.solis', True), ('.legion', True), ('.solis-other', False), ('.legion-other', False)):
            path = str(self.home / folder / 'security.json')
            found = guard.check('Write', {'file_path': path}, {'cwd': str(self.cwd)})
            self.assertEqual(found is not None, stopped, folder)


if __name__ == '__main__':
    unittest.main()
