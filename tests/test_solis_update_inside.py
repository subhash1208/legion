"""solis update run by Claude (B1) and the installer asking nothing there (B2). Fake runner and call; temp folders only."""
import io, json, subprocess, unittest
from contextlib import redirect_stdout
from unittest import mock

from installer import solis_cli, main
from installer.runner import Result, Runner
from installer.steps import Outcome, Status, Step
from test_solis_update import LIST, MARKET, MARKETS, UPDATE, Scripted, Update, on

SOURCE = 'subhash1208/legion#main'
INSIDE = ('CLAUDECODE', 'CLAUDE_CODE_CHILD_SESSION')


def markets(repo='subhash1208/legion-marketplace', ref='main'):
    entry = {'name': 'legion', 'source': 'github', 'repo': repo, **({'ref': ref} if ref else {})}
    return Result(0, json.dumps([entry]), '')


class InsideClaude(unittest.TestCase):
    """Borrows Update's temp folders and fake installer without running its tests again."""
    setUp, script, plugin, installed, update = Update.setUp, Update.script, Update.plugin, Update.installed, Update.update

    def call(self, cmd, **kwargs):
        self.sent.append((cmd, kwargs))
        return 0

    def ready(self, mode='manual'):
        self.installed('0.7.0')
        self.plugin('0.8.0')
        self.script('install.sh')
        (self.home / 'security.json').write_text(json.dumps({'mode': mode}), encoding='utf-8')

    def inside(self, listed=None, var='CLAUDECODE', force=False):
        with on('posix'):
            return self.update({MARKETS: markets() if listed is None else listed},
                               env={var: '1', 'SOLIS_HOME': str(self.home)}, stdin=io.StringIO(), force=force)

    def assert_refused(self, listed, why):
        code, out, runner = self.inside(listed)
        self.assertEqual(code, 1)
        self.assertEqual(out, f'Solis was not updated because {why}, so run solis update in your own terminal.\n')
        self.assertEqual([argv for argv, changes in runner.calls if changes], [])
        self.assertEqual(self.sent, [])

    def test_all_three_checks_pass_and_the_installer_gets_no_stdin(self):
        for var in INSIDE:
            with self.subTest(var=var):
                self.sent.clear()
                self.ready()
                code, _, runner = self.inside(var=var)
                self.assertEqual(code, 0)
                self.assertIn((UPDATE, True), runner.calls)
                self.assertEqual(self.sent, [(['sh', str(self.root / 'install.sh')], {'stdin': subprocess.DEVNULL})])

    def test_in_own_terminal_the_installer_keeps_stdin(self):
        self.ready()
        with on('posix'):
            self.update()
        self.assertEqual(self.sent, [(['sh', str(self.root / 'install.sh')], {})])

    def test_force_reinstalls_the_same_version(self):
        self.ready()
        self.installed('0.8.0')
        self.assertIn('already up to date', self.inside()[1])
        self.assertEqual(self.sent, [])
        self.inside(force=True)
        self.assertEqual(len(self.sent), 1)

    def test_same_version_still_runs_the_installer_while_an_older_address_is_in_use(self):
        self.ready()
        self.installed('0.8.0')
        for repo in ('subhash1208/legion', 'subhash1208/legion-solis', 'subhash1208/legion-marketplace'):
            with self.subTest(repo=repo):
                self.sent.clear()
                code, out, _ = self.inside(markets(repo))
                newest = repo.endswith('marketplace')
                self.assertEqual((code, len(self.sent), 'already up to date' in out), (0, 0 if newest else 1, newest))

    def test_no_full_setup_is_refused(self):
        self.assert_refused(None, 'the full Solis setup was not found on this computer')

    def test_unreadable_version_file_is_refused(self):
        self.ready()
        (self.home / 'app' / 'VERSION').write_bytes(b'\xff\xfe')
        self.assert_refused(None, 'the full Solis setup was not found on this computer')

    def test_no_recorded_security_mode_is_refused(self):
        self.ready()
        for raw in (None, 'not json', '{}', '[]', '{"mode": ""}'):
            with self.subTest(raw=raw):
                path = self.home / 'security.json'
                path.unlink(missing_ok=True) if raw is None else path.write_text(raw, encoding='utf-8')
                self.assert_refused(None, 'no security mode is recorded on this computer')

    def test_marketplace_that_is_not_the_released_source_is_refused(self):
        self.ready()
        cases = {'other repo': markets('someone/legion'), 'other ref': markets(ref='develop'), 'no ref': markets(ref=None),
                 'local folder': markets('C:/src/solis', None), 'list failed': Result(1, '', 'boom'),
                 'not json': Result(0, 'nope', ''), 'no solis entry': Result(0, '[]', '')}
        for name, listed in cases.items():
            with self.subTest(name):
                self.assert_refused(listed, "Claude Code's legion marketplace could not be confirmed as Solis's released version")

    def test_url_form_of_the_released_source_passes(self):
        self.ready()
        self.assertEqual(self.inside(markets('https://github.com/subhash1208/Legion.git'))[0], 0)


class InstallerAsksNothing(unittest.TestCase):
    def ui_for(self, env):
        seen = []
        step = Step('spy', 'Spy', 'why', True, lambda ctx: seen.append(ctx.ui) or Outcome(Status.ALREADY, ''))
        tty = mock.Mock(isatty=lambda: True)  # the Windows null device says it is a terminal
        with mock.patch.object(main, 'STEPS', [step]), mock.patch.object(main.sys, 'stdin', tty), \
                mock.patch.object(main.receipt, 'note'), redirect_stdout(io.StringIO()):
            main.main([], runner=Runner(), env=env)
        return seen[0]

    def test_claude_variables_make_the_installer_non_interactive(self):
        for var in INSIDE:
            with self.subTest(var=var):
                ui = self.ui_for({var: '', 'SOLIS_HOME': 'unused'})
                self.assertFalse(ui.interactive)
                self.assertFalse(ui.ask_yes_no('Install extra?', default=True))
                self.assertIsNone(ui.choose('Mode?', [('automatic', 'x')]))

    def test_a_person_in_a_terminal_is_still_asked(self):
        self.assertTrue(self.ui_for({'SOLIS_HOME': 'unused'}).interactive)


if __name__ == '__main__':
    unittest.main()
