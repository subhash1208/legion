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
MARKETS = ('claude', 'plugin', 'marketplace', 'list', '--json')
NOTE = 'Chats that are already open keep the old Legion until you type /reload-plugins or start a new chat.'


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
        self.home = Path(tmp.name) / 'legion-home'
        self.sent, self.exit_code = [], 7

    def script(self, name):
        (self.root / name).write_text('# dummy installer\n', encoding='utf-8')

    def plugin(self, version):
        (self.root / '.claude-plugin').mkdir(exist_ok=True)
        (self.root / '.claude-plugin' / 'plugin.json').write_text(json.dumps({'version': version}), encoding='utf-8')

    def installed(self, version):
        (self.home / 'app').mkdir(parents=True, exist_ok=True)
        (self.home / 'app' / 'VERSION').write_text(version + '\r\n', encoding='utf-8')

    def call(self, cmd):
        self.sent.append(cmd)
        return self.exit_code

    def update(self, replies=None, env=None, stdin=None, force=False):
        listing = Result(0, json.dumps([{'id': 'legion@legion', 'installPath': str(self.root)}]), '')
        names = Result(0, json.dumps([{'name': 'legion'}]), '')
        runner = Scripted({LIST: listing, MARKETS: names, **(replies or {})})
        out = io.StringIO()
        env = {'LEGION_HOME': str(self.home)} if env is None else env
        with redirect_stdout(out):
            code = legion_cli.update(env, Tty() if stdin is None else stdin,
                                     runner=runner, call=self.call, force=force)
        return code, out.getvalue(), runner

    def test_update_without_a_terminal_outside_claude_refuses_and_runs_nothing(self):
        code, out, runner = self.update(env={'LEGION_HOME': str(self.home)}, stdin=io.StringIO())
        self.assertEqual(code, 1)
        self.assertIn('Run legion update in your own terminal, not inside Claude', out)
        self.assertEqual(runner.calls, [])
        self.assertEqual(self.sent, [])

    def test_update_from_claude_without_the_full_setup_refuses_and_runs_nothing(self):
        code, out, runner = self.update(env={'CLAUDECODE': '1', 'LEGION_HOME': str(self.home)})
        self.assertEqual(code, 1)
        self.assertIn('the full Legion setup was not found on this computer, so run legion update in your own terminal.', out)
        self.assertEqual(runner.calls, [])
        self.assertEqual(self.sent, [])

    def test_update_runs_marketplace_then_plugin_update_in_order(self):
        code, out, runner = self.update()
        self.assertEqual(runner.calls[:3], [(MARKETS, False), (MARKET, True), (UPDATE, True)])
        self.assertIn('Updating the Legion plugin...', out)

    def test_update_without_runner_builds_runner_with_busy_factory(self):
        built = []

        def make(**kwargs):
            built.append(kwargs)
            return Scripted({LIST: Result(0, '[]', '')})  # no plugin listed: stops before any installer runs
        out = io.StringIO()
        with mock.patch.object(legion_cli, 'Runner', side_effect=make), mock.patch.object(legion_cli, 'subprocess'):
            with redirect_stdout(out):
                code = legion_cli.update({'LEGION_HOME': str(self.home)}, Tty(), call=self.call)
        self.assertEqual(len(built), 1)
        self.assertIsNotNone(built[0]['busy'])
        self.assertIs(built[0]['busy']().stream, out)  # the working line goes to the same stdout
        self.assertEqual((code, self.sent), (1, []))

    def test_update_with_injected_runner_never_builds_a_runner(self):
        with mock.patch.object(legion_cli, 'Runner') as cls, mock.patch.object(legion_cli, 'subprocess'):
            self.update()
        cls.assert_not_called()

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

    def test_update_same_version_says_up_to_date_and_skips_installer(self):
        self.plugin('0.1.3')
        self.installed('0.1.3')
        self.script('install.sh')
        with on('posix'):
            code, out, runner = self.update()
        self.assertEqual(code, 0)
        self.assertIn('Legion is already up to date (0.1.3). To run the installer anyway: legion update --force', out)
        self.assertNotIn(NOTE, out)
        self.assertEqual(self.sent, [])
        self.assertEqual([argv for argv, _ in runner.calls[:3]], [MARKETS, MARKET, UPDATE])

    def test_update_installer_success_prints_open_chats_note(self):
        self.script('install.sh')
        self.exit_code = 0
        with on('posix'):
            code, out, _ = self.update()
        self.assertEqual(code, 0)
        self.assertIn(NOTE, out)

    def test_update_installer_failure_passes_code_and_no_open_chats_note(self):
        self.script('install.sh')
        self.exit_code = 3
        with on('posix'):
            code, out, _ = self.update()
        self.assertEqual(code, 3)
        self.assertNotIn(NOTE, out)

    def test_update_same_version_with_force_runs_installer(self):
        self.plugin('0.1.3')
        self.installed('0.1.3')
        self.script('install.sh')
        with on('posix'):
            code, out, _ = self.update(force=True)
        self.assertEqual(self.sent, [['sh', str(self.root / 'install.sh')]])
        self.assertNotIn('already up to date', out)
        self.assertEqual(code, 7)

    def test_update_different_version_runs_installer(self):
        self.plugin('0.1.4')
        self.installed('0.1.3')
        self.script('install.sh')
        with on('posix'):
            code, out, _ = self.update()
        self.assertEqual(self.sent, [['sh', str(self.root / 'install.sh')]])
        self.assertNotIn('already up to date', out)

    def test_update_missing_app_version_runs_installer(self):
        self.plugin('0.1.3')
        self.script('install.sh')
        with on('posix'):
            self.update()
        self.assertEqual(self.sent, [['sh', str(self.root / 'install.sh')]])

    def test_update_app_version_that_is_a_folder_runs_installer(self):
        self.plugin('0.1.3')
        (self.home / 'app' / 'VERSION').mkdir(parents=True)
        self.script('install.sh')
        with on('posix'):
            self.update()
        self.assertEqual(self.sent, [['sh', str(self.root / 'install.sh')]])

    def test_update_unreadable_plugin_json_runs_installer(self):
        self.installed('0.1.3')
        self.script('install.sh')
        path = self.root / '.claude-plugin' / 'plugin.json'
        for raw in (None, b'not json', b'{}', b'[]', b'{"version": null}', b'\xff\xfe'):
            with self.subTest(raw=raw):
                self.sent.clear()
                path.parent.mkdir(exist_ok=True)
                if raw is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(raw)
                with on('posix'):
                    self.update()
                self.assertEqual(self.sent, [['sh', str(self.root / 'install.sh')]])

    def test_main_routes_update_to_update(self):
        env, stdin = {'LEGION_HOME': str(self.home)}, Tty()
        with mock.patch.object(legion_cli, 'update', return_value=5) as update:
            self.assertEqual(legion_cli.main(['update'], env=env, stdin=stdin), 5)
        update.assert_called_once_with(env, stdin, force=False)

    def test_main_update_force_routes_force_true(self):
        env, stdin = {'LEGION_HOME': str(self.home)}, Tty()
        with mock.patch.object(legion_cli, 'update', return_value=0) as update:
            legion_cli.main(['update', '--force'], env=env, stdin=stdin)
        update.assert_called_once_with(env, stdin, force=True)

    def test_parse_update_force_flag_defaults_off(self):
        self.assertFalse(legion_cli.parse(['update']).force)
        self.assertTrue(legion_cli.parse(['update', '--force']).force)

    def test_parse_update_has_help_for_the_person(self):
        self.assertEqual(legion_cli.parse(['update']).cmd, 'update')
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            legion_cli.parse(['--help'])
        self.assertIn('update Legion: the plugin, then the installer', out.getvalue())


if __name__ == '__main__':
    unittest.main()
