"""legion update: plugin update, then the installer from the updated copy. Fake runner and call; temp folders only."""
import io, json, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from installer import legion_cli
from installer.runner import Result, Runner

MARKET = ('claude', 'plugin', 'marketplace', 'update', 'legion')
UPDATE = ('claude', 'plugin', 'update', 'legion@legion')
LIST = ('claude', 'plugin', 'list')


class Tty(io.StringIO):
    def isatty(self):
        return True


class Scripted(Runner):
    """Records every command; `replies` maps an argv prefix to its Result, anything else exits 0."""

    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def run(self, argv, *, changes=False, timeout=600, env=None):
        self.calls.append((tuple(argv), changes))
        for prefix, result in self.replies.items():
            if tuple(argv[:len(prefix)]) == prefix:
                return result
        return Result(0, '', '')


def on(os_name):
    """Pretend to be Windows or POSIX inside legion_cli only; the real os module stays untouched."""
    return mock.patch.object(legion_cli, 'os', SimpleNamespace(name=os_name))


class Update(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'legion-0.1.1'
        self.root.mkdir()
        self.sent, self.exit_code = [], 7

    def script(self, name):
        (self.root / name).write_text('# dummy installer\n', encoding='utf-8')

    def call(self, cmd):
        self.sent.append(cmd)
        return self.exit_code

    def update(self, replies=None, env=None, stdin=None):
        listing = Result(0, json.dumps([{'id': 'legion@legion', 'installPath': str(self.root)}]), '')
        runner = Scripted({LIST: listing, **(replies or {})})
        out = io.StringIO()
        with redirect_stdout(out):
            code = legion_cli.update({} if env is None else env, Tty() if stdin is None else stdin,
                                     runner=runner, call=self.call)
        return code, out.getvalue(), runner

    def test_update_from_claude_refuses_and_runs_nothing(self):
        for env, stdin in (({'CLAUDECODE': '1'}, Tty()), ({}, io.StringIO())):
            with self.subTest(env=env):
                code, out, runner = self.update(env=env, stdin=stdin)
                self.assertEqual(code, 1)
                self.assertIn('Run legion update in your own terminal, not inside Claude', out)
                self.assertEqual(runner.calls, [])
                self.assertEqual(self.sent, [])

    def test_update_runs_marketplace_then_plugin_update_in_order(self):
        code, out, runner = self.update()
        self.assertEqual(runner.calls[:2], [(MARKET, True), (UPDATE, True)])
        self.assertIn('Updating the Legion plugin...', out)

    def test_update_marketplace_failure_stops_before_plugin_update(self):
        code, out, runner = self.update({MARKET: Result(1, '', 'no marketplace')})
        self.assertEqual(code, 1)
        self.assertIn('Could not update the Legion plugin: no marketplace', out)
        self.assertNotIn(UPDATE, [argv for argv, _ in runner.calls])
        self.assertEqual(self.sent, [])

    def test_update_plugin_failure_stops_the_installer(self):
        code, out, runner = self.update({UPDATE: Result(1, '', 'plugin not found')})
        self.assertEqual(code, 1)
        self.assertIn('Could not update the Legion plugin: plugin not found', out)
        self.assertEqual(self.sent, [])

    def test_update_failure_message_prefers_stderr_then_stdout(self):
        _, out, _ = self.update({UPDATE: Result(1, 'OUT\n', 'ERR\n')})
        self.assertIn('Could not update the Legion plugin: ERR', out)
        self.assertNotIn('OUT', out)
        _, out, _ = self.update({UPDATE: Result(1, 'OUT\n', '')})
        self.assertIn('Could not update the Legion plugin: OUT', out)

    def test_update_plugin_not_found_after_update_says_could_not_find(self):
        for listing in (Result(0, '[]', ''), Result(0, 'not json', ''), Result(1, '', 'boom')):
            with self.subTest(listing=listing):
                self.sent.clear()
                code, out, _ = self.update({LIST: listing})
                self.assertEqual(code, 1)
                self.assertIn('Could not find the updated Legion plugin', out)
                self.assertEqual(self.sent, [])

    def test_update_folder_without_this_oses_installer_says_could_not_find(self):
        for os_name, other in (('nt', 'install.sh'), ('posix', 'install.ps1')):
            with self.subTest(os=os_name):
                self.script(other)
                with on(os_name):
                    code, out, _ = self.update()
                self.assertEqual(code, 1)
                self.assertIn('Could not find the updated Legion plugin', out)
                self.assertEqual(self.sent, [])
                (self.root / other).unlink()

    def test_update_windows_runs_powershell_installer_from_plugin_copy(self):
        self.script('install.ps1')
        with on('nt'):
            code, out, _ = self.update()
        self.assertEqual(self.sent, [['powershell', '-ExecutionPolicy', 'Bypass', '-File', str(self.root / 'install.ps1')]])
        self.assertIn('Running the Legion installer from the updated plugin...', out)
        self.assertEqual(code, 7)

    def test_update_posix_runs_sh_installer_from_plugin_copy(self):
        self.script('install.sh')
        with on('posix'):
            code, _, _ = self.update()
        self.assertEqual(self.sent, [['sh', str(self.root / 'install.sh')]])
        self.assertEqual(code, 7)

    def test_update_returns_installer_exit_code(self):
        self.script('install.sh')
        for exit_code in (0, 3):
            with self.subTest(exit_code=exit_code), on('posix'):
                self.exit_code = exit_code
                code, _, _ = self.update()
                self.assertEqual(code, exit_code)

    def test_main_routes_update_to_update(self):
        env, stdin = {'LEGION_HOME': str(self.root)}, Tty()
        with mock.patch.object(legion_cli, 'update', return_value=5) as update:
            self.assertEqual(legion_cli.main(['update'], env=env, stdin=stdin), 5)
        update.assert_called_once_with(env, stdin)

    def test_parse_update_has_help_for_the_person(self):
        self.assertEqual(legion_cli.parse(['update']).cmd, 'update')
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            legion_cli.parse(['--help'])
        self.assertIn('update Legion: the plugin, then the installer', out.getvalue())


if __name__ == '__main__':
    unittest.main()
