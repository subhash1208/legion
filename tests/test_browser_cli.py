"""`solis browser` arguments, page refusals, exit codes, the watch setting and `open`; no browser is started."""
import io, os, sys, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402

from engine import browser, browser_cli  # noqa: E402
from engine.browser import BrowserError  # noqa: E402
from installer import profile, solis_cli  # noqa: E402

NO_BROWSER = 'No Chrome, Edge or Chromium was found'
WATCH = 'Testing in a window you can watch'
HIDDEN = 'Testing in a hidden browser'
NO_SCREEN = 'there is no screen here, so this check runs hidden.'


class BrowserCli(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / 'project'
        self.root.mkdir()
        (self.root / 'index.html').write_text('<p>hi</p>', encoding='utf-8')
        (self.root / 'notes.txt').write_text('x', encoding='utf-8')
        (self.base / 'secret.html').write_text('<p>outside</p>', encoding='utf-8')
        self.home = self.base / 'solis'
        # a screen is set so the watch tests do not depend on the machine; the browser path is missing on purpose
        self.env = {'CLAUDE_PROJECT_DIR': str(self.root), 'SOLIS_HOME': str(self.home), 'DISPLAY': ':0',
                    'SOLIS_BROWSER': str(self.base / 'missing-browser.exe')}

    def cli(self, *argv, env=None):
        """Run `solis browser` in-process; returns (exit code, output lines)."""
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = browser_cli.main(list(argv), env=self.env if env is None else env)
        return code, out.getvalue().splitlines()

    def run_with_fake_browser(self, *argv, env=None):
        """Run check with a browser program found but its start refused, so nothing starts; returns (code, lines, launch)."""
        launch = mock.Mock(side_effect=BrowserError('stopped here'))
        with mock.patch.object(browser, 'find', return_value='C:/fake/chrome.exe'), mock.patch.object(browser, 'launch', launch):
            code, lines = self.cli(*argv, env=env)
        return code, lines, launch

    def test_page_target_refuses_other_sites_and_schemes(self):
        for text in ('https://example.com/index.html', 'http://example.com/', '//example.com/x', 'file:///C:/x/index.html',
                     'ftp://localhost/x', 'http://localhost.evil.com:8080/', 'http://localhost@evil.test/',
                     'http://127.0.0.1.evil.com/', 'http://0.0.0.0:8080/', 'http://localhost:0/', 'http://localhost:99999/'):
            with self.subTest(page=text):
                url, why = browser_cli.page_target(text, self.root)
                self.assertIsNone(url)
                self.assertIn('only http://localhost', why)

    def test_page_target_accepts_local_pages(self):
        for text in ('http://localhost/', 'http://localhost:8080/a/b?x=1', 'http://127.0.0.1:5000/', 'http://[::1]:5000/',
                     'http://LOCALHOST/', 'index.html', str(self.root / 'index.html')):
            with self.subTest(page=text):
                url, why = browser_cli.page_target(text, self.root)
                self.assertIsNotNone(url, why)
        self.assertTrue(browser_cli.page_target('index.html', self.root)[0].startswith('file:'))

    def test_page_target_refuses_files_outside_or_not_html(self):
        for text in ('../secret.html', 'sub/../../secret.html', str(self.base / 'secret.html'), 'notes.txt',
                     'missing.html', ''):
            with self.subTest(page=text):
                url, why = browser_cli.page_target(text, self.root)
                self.assertIsNone(url)
                self.assertTrue(why)

    def test_page_target_refuses_link_to_file_outside(self):
        try:
            os.symlink(self.base / 'secret.html', self.root / 'link.html')
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'cannot create a link here ({exc.__class__.__name__})')
        url, why = browser_cli.page_target('link.html', self.root)
        self.assertIsNone(url)
        self.assertIn('inside the project folder', why)

    def test_check_refused_page_exits_2_with_one_line(self):
        for page in ('https://example.com/', '../secret.html', 'notes.txt'):
            with self.subTest(page=page):
                code, lines = self.cli('check', page)
                self.assertEqual(code, 2)
                self.assertEqual(len(lines), 1)

    def test_check_with_missing_browser_program_exits_2(self):
        code, lines = self.cli('check', 'index.html')
        self.assertEqual(code, 2)
        self.assertIn('SOLIS_BROWSER must be', lines[0])

    def test_solis_browser_setting_that_is_not_allowed_exits_2(self):
        (self.root / 'fake.exe').write_text('x', encoding='utf-8')
        for value in ('chrome.exe', 'firefox', str(self.root / 'fake.exe'), str(self.root.parent / 'no.exe')):
            with self.subTest(value=value):
                code, lines = self.cli('check', 'index.html', env={**self.env, 'SOLIS_BROWSER': value})
                self.assertEqual(code, 2)
                self.assertEqual(len(lines), 1)

    def test_solis_browser_full_path_with_other_name_or_relative_path_exits_2(self):
        (self.base / 'bin').mkdir()
        (self.base / 'bin' / 'chrome.exe').write_text('x', encoding='utf-8')
        for name in ('notepad.exe', 'chrome.cmd'):
            (self.base / name).write_text('x', encoding='utf-8')
        old = os.getcwd()
        os.chdir(self.base)
        self.addCleanup(os.chdir, old)
        for value in (str(self.base / 'notepad.exe'), str(self.base / 'chrome.cmd'), 'bin/chrome.exe'):
            with self.subTest(value=value):
                code, lines = self.cli('check', 'index.html', env={**self.env, 'SOLIS_BROWSER': value})
                self.assertEqual(code, 2)
                self.assertIn('SOLIS_BROWSER must be', lines[0])

    def test_no_browser_installed_exits_3(self):
        env = {k: v for k, v in self.env.items() if k != 'SOLIS_BROWSER'}
        with mock.patch.object(browser, '_fixed', return_value=[]), mock.patch.object(browser.shutil, 'which', return_value=None):
            code, lines = self.cli('check', 'index.html', env=env)
        self.assertEqual(code, 3)
        self.assertIn(NO_BROWSER, lines[0])

    def test_bad_arguments_exit_2(self):
        for argv in ([], ['check'], ['check', 'index.html', '--watch', '--hidden'], ['open'], ['nothing', 'index.html']):
            with self.subTest(argv=argv):
                self.assertEqual(self.cli(*argv)[0], 2)

    def test_check_steps_file_outside_project_or_missing_exits_2(self):
        (self.base / 'steps.json').write_text('[{"click": "#a"}]', encoding='utf-8')
        for steps in (str(self.base / 'steps.json'), 'no-such-steps.json'):
            with self.subTest(steps=steps):
                code, lines = self.cli('check', 'index.html', '--steps', steps)
                self.assertEqual(code, 2)
                self.assertEqual(len(lines), 1)

    def test_shot_dir_outside_project_and_temp_is_refused(self):
        elsewhere = self.base / 'elsewhere'
        with mock.patch.object(browser_cli.tempfile, 'gettempdir', return_value=str(self.base / 'tmp-only')):
            with self.assertRaises(ValueError):
                browser_cli.shot_dir(str(elsewhere), self.root)
            self.assertEqual(self.cli('check', 'index.html', '--shots', str(elsewhere))[0], 2)
        self.assertFalse(elsewhere.exists())

    def test_shot_dir_inside_project_or_temp_is_created(self):
        inside = browser_cli.shot_dir('shots/run1', self.root)
        self.assertTrue(inside.is_dir())
        with mock.patch.object(browser_cli.tempfile, 'gettempdir', return_value=str(self.base)):
            temp = browser_cli.shot_dir(str(self.base / 'tempshots'), self.root)
        self.assertTrue(temp.is_dir())

    def test_check_shots_onto_existing_file_exits_2(self):
        self.assertEqual(self.cli('check', 'index.html', '--shots', 'index.html')[0], 2)

    def test_watch_flag_shows_window(self):
        code, lines, launch = self.run_with_fake_browser('check', 'index.html', '--watch')
        self.assertIs(launch.call_args.args[1], True)
        self.assertTrue(lines[0].startswith(WATCH))
        self.assertEqual(code, 3)

    def test_no_flag_and_no_saved_setting_runs_hidden(self):
        code, lines, launch = self.run_with_fake_browser('check', 'index.html')
        self.assertIs(launch.call_args.args[1], False)
        self.assertTrue(lines[0].startswith(HIDDEN))

    def test_hidden_flag_beats_saved_watch_setting(self):
        profile.write(self.home, {'watch': True})
        _, lines, launch = self.run_with_fake_browser('check', 'index.html', '--hidden')
        self.assertIs(launch.call_args.args[1], False)
        self.assertTrue(lines[0].startswith(HIDDEN))

    def test_saved_watch_setting_shows_window_without_flag(self):
        profile.write(self.home, {'watch': True})
        _, lines, launch = self.run_with_fake_browser('check', 'index.html')
        self.assertIs(launch.call_args.args[1], True)
        self.assertTrue(lines[0].startswith(WATCH))

    def test_saved_watch_no_runs_hidden(self):
        profile.write(self.home, {'watch': False})
        _, _, launch = self.run_with_fake_browser('check', 'index.html')
        self.assertIs(launch.call_args.args[1], False)

    def test_profile_set_watch_saves_yes_and_no(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(solis_cli.main(['profile', 'set', 'watch=yes'], env=self.env), 0)
            self.assertIs(profile.read(self.home)['watch'], True)
            _, _, launch = self.run_with_fake_browser('check', 'index.html')
            self.assertIs(launch.call_args.args[1], True)
            self.assertEqual(solis_cli.main(['profile', 'set', 'watch=no'], env=self.env), 0)
        self.assertIs(profile.read(self.home)['watch'], False)

    def test_profile_set_watch_rejects_other_values(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = solis_cli.main(['profile', 'set', 'watch=maybe'], env=self.env)
        self.assertEqual(code, 2)
        self.assertIn('watch must be yes or no', out.getvalue())
        self.assertIsNone(profile.read(self.home))

    def test_watch_in_cloud_session_runs_hidden_with_note(self):
        env = {**self.env, 'CLAUDE_CODE_REMOTE': 'true'}
        _, lines, launch = self.run_with_fake_browser('check', 'index.html', '--watch', env=env)
        self.assertIs(launch.call_args.args[1], False)
        self.assertTrue(lines[0].startswith(HIDDEN))
        self.assertTrue(lines[0].endswith(NO_SCREEN))

    def test_watch_on_linux_without_display_runs_hidden_with_note(self):
        env = {k: v for k, v in self.env.items() if k != 'DISPLAY'}
        with mock.patch.object(browser_cli, 'sys', mock.Mock(platform='linux')):
            _, lines, launch = self.run_with_fake_browser('check', 'index.html', '--watch', env=env)
        self.assertIs(launch.call_args.args[1], False)
        self.assertTrue(lines[0].endswith(NO_SCREEN))

    def test_no_screen_detects_cloud_and_display_less_linux(self):
        with mock.patch.object(browser_cli, 'sys', mock.Mock(platform='linux')):
            self.assertTrue(browser_cli.no_screen({}))
            self.assertFalse(browser_cli.no_screen({'DISPLAY': ':0'}))
            self.assertFalse(browser_cli.no_screen({'WAYLAND_DISPLAY': 'wayland-0'}))
        with mock.patch.object(browser_cli, 'sys', mock.Mock(platform='darwin')):
            self.assertFalse(browser_cli.no_screen({}))
        self.assertTrue(browser_cli.no_screen({'CLAUDE_CODE_REMOTE': 'true'}))

    def test_open_without_screen_prints_path_and_opens_nothing(self):
        env = {**self.env, 'CLAUDE_CODE_REMOTE': 'true'}
        with mock.patch.object(browser_cli.webbrowser, 'open') as wb, \
                mock.patch.object(browser_cli.os, 'startfile', create=True) as sf:
            code, lines = self.cli('open', 'index.html', env=env)
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith('There is no screen here, so I cannot open it. The page is at: file:'))
        wb.assert_not_called()
        sf.assert_not_called()

    def test_open_with_mocked_system_opens_page(self):
        with mock.patch.object(browser_cli.webbrowser, 'open', return_value=True) as wb, \
                mock.patch.object(browser_cli.os, 'startfile', create=True) as sf:
            code, lines = self.cli('open', 'index.html')
        self.assertEqual((code, lines), (0, ['Opened index.html in your browser.']))
        if os.name == 'nt':
            self.assertEqual(Path(sf.call_args.args[0]), self.root / 'index.html')
            wb.assert_not_called()
        else:
            wb.assert_called_once()

    def test_open_failure_is_one_plain_line(self):
        if os.name == 'nt':
            boom = mock.patch.object(browser_cli.os, 'startfile', create=True, side_effect=OSError(2, 'No app'))
        else:
            boom = mock.patch.object(browser_cli.webbrowser, 'open', return_value=False)
        with boom:
            code, lines = self.cli('open', 'index.html')
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 1)

    def test_open_refused_page_opens_nothing(self):
        with mock.patch.object(browser_cli.webbrowser, 'open') as wb:
            code, _ = self.cli('open', 'https://example.com/')
        self.assertEqual(code, 2)
        wb.assert_not_called()


if __name__ == '__main__':
    unittest.main()
