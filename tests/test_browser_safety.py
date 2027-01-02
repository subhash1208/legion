"""`solis browser` safety: network paths refused before any file access, which-hits and install paths, taskkill, shots, report limits, launch flags."""
import base64, builtins, io, os, sys, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402

from engine import browser, browser_check, browser_cli, browser_steps  # noqa: E402
from engine.browser_page import Page  # noqa: E402

NETWORK_TEXTS = ('//server/share/index.html', '\\\\server\\share\\index.html', '\\/server/index.html', '/\\server\\index.html',
                 '//?/C:/x.html', '\\\\?\\C:\\x\\index.html', '\\\\.\\pipe\\x.html', 'file://server/x')


class Stub:
    """A command sink: records calls, and answers a screenshot with PNG bytes."""

    def __init__(self, fail=False):
        self.on_event, self.fail, self.calls = None, fail, []

    def send(self, method, params=None, session=None):
        self.calls.append(method)

    def call(self, method, params=None, session=None):
        self.calls.append(method)
        if self.fail:
            raise AssertionError('the page must not be asked for a screenshot')
        return {'data': base64.b64encode(b'PNG').decode()}


class NoCdp:
    def pump(self, seconds):
        pass


class FakePage:
    """The part of a Page that the audit uses."""

    def __init__(self, title='T', cut=()):
        self.title, self.cut, self.cdp = title, list(cut), NoCdp()

    def act(self, op, *args):
        if op == 'text':
            return {'title': self.title, 'text': 'hello'}
        return {'sideways': False, 'cut': self.cut}

    def set_size(self, w, h):
        pass

    def reload(self):
        return None


class Safety(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / 'project'
        self.root.mkdir()
        (self.root / 'index.html').write_text('<p>hi</p>', encoding='utf-8')
        self.env = {'CLAUDE_PROJECT_DIR': str(self.root), 'SOLIS_HOME': str(self.base / 'solis')}

    def forbid_file_access(self):
        """Any path call, stat, open or link read fails the test: a refused text must never reach the disk."""
        boom = AssertionError('a file was touched')
        for owner, name in ((Path, 'resolve'), (os, 'stat'), (os, 'lstat'), (builtins, 'open')):
            patch = mock.patch.object(owner, name, side_effect=boom)
            patch.start()
            self.addCleanup(patch.stop)

    def test_network_pages_refused_before_any_file_access(self):
        parsed = [(text, browser_cli.parser().parse_args(['check', text])) for text in NETWORK_TEXTS]  # argparse reads files too
        self.forbid_file_access()
        for text, args in parsed:
            with self.subTest(text=text), redirect_stdout(io.StringIO()):
                self.assertEqual(browser_cli.check(args, self.root, self.env), 2)
                self.assertIsNone(browser_cli.page_target(text, self.root)[0])

    def test_network_steps_and_shots_refused_before_any_file_access(self):
        self.forbid_file_access()
        for text in NETWORK_TEXTS[:-1]:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    browser_steps.load(text, self.root)
                with self.assertRaises(ValueError):
                    browser_cli.shot_dir(text, self.root)

    def test_file_server_text_for_steps_and_shots_refused_before_any_file_access(self):
        self.forbid_file_access()
        with self.assertRaises(ValueError):
            browser_steps.load('file://server/x', self.root)
        with self.assertRaises(ValueError):
            browser_cli.shot_dir('file://server/x', self.root)

    def test_links_to_network_paths_are_refused(self):
        try:
            os.symlink('//server/share/index.html', self.root / 'net.html')
            os.symlink('//server/share/steps.json', self.root / 'net.json')
            os.symlink('//server/share', self.root / 'netdir', target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'cannot create a link here ({exc.__class__.__name__})')
        self.assertIsNone(browser_cli.page_target('net.html', self.root)[0])
        with self.assertRaises(ValueError):
            browser_steps.load('net.json', self.root)
        with self.assertRaises(ValueError):
            browser_cli.shot_dir('netdir', self.root)

    def test_which_hit_in_project_or_current_folder_is_not_used(self):
        cwd_dir = self.base / 'cwdir'
        cwd_dir.mkdir()
        project_chrome, cwd_edge = self.root / 'chrome.exe', cwd_dir / 'msedge.exe'
        project_chrome.write_text('x', encoding='utf-8')
        cwd_edge.write_text('x', encoding='utf-8')
        old = os.getcwd()
        os.chdir(cwd_dir)
        self.addCleanup(os.chdir, old)
        hits = {'chrome': str(project_chrome), 'msedge': str(cwd_edge)}
        with mock.patch.object(browser, '_fixed', return_value=[]), \
                mock.patch.object(browser.shutil, 'which', side_effect=hits.get):
            self.assertIsNone(browser.find(self.env))

    @unittest.skipUnless(os.name == 'nt', 'Windows install folders')
    def test_fixed_install_paths_come_before_path(self):
        edge = self.base / 'pf' / 'Microsoft' / 'Edge' / 'Application'
        edge.mkdir(parents=True)
        (edge / 'msedge.exe').write_text('x', encoding='utf-8')
        on_path = self.base / 'onpath' / 'chrome.exe'
        on_path.parent.mkdir()
        on_path.write_text('x', encoding='utf-8')
        env = {**self.env, 'PROGRAMFILES': str(self.base / 'pf'), 'PROGRAMFILES(X86)': str(self.base / 'none'),
               'LOCALAPPDATA': str(self.base / 'none')}
        with mock.patch.object(browser.shutil, 'which', side_effect=lambda exe: str(on_path) if exe == 'chrome' else None):
            self.assertEqual(Path(browser.find(env)), edge / 'msedge.exe')

    @unittest.skipUnless(os.name == 'nt', 'taskkill is a Windows program')
    def test_taskkill_is_called_by_full_path(self):
        real = browser._taskkill()
        self.assertEqual(Path(real).name.lower(), 'taskkill.exe')
        self.assertTrue(Path(real).parent.is_dir())
        proc = mock.Mock(pid=4321)
        proc.poll.return_value = None
        full = r'C:\Windows\System32\taskkill.exe'
        with mock.patch.object(browser.subprocess, 'run') as run, mock.patch.object(browser, '_taskkill', return_value=full), \
                mock.patch.object(browser.os.path, 'isfile', return_value=True):
            browser._stop(proc)
        self.assertEqual(run.call_args.args[0], [full, '/T', '/F', '/PID', '4321'])

    @unittest.skipUnless(os.name == 'nt', 'taskkill is a Windows program')
    def test_missing_taskkill_falls_back_to_killing_the_process(self):
        proc = mock.Mock(pid=4321)
        proc.poll.return_value = None
        with mock.patch.object(browser.subprocess, 'run') as run, mock.patch.object(browser, '_taskkill', return_value='x.exe'), \
                mock.patch.object(browser.os.path, 'isfile', return_value=False):
            browser._stop(proc)
        run.assert_not_called()
        proc.kill.assert_called_once()

    def test_shot_name_that_is_a_link_leaves_the_target_alone(self):
        shots, target = self.root / 'shots', self.base / 'outside.png'
        shots.mkdir()
        target.write_bytes(b'original')
        try:
            os.symlink(target, shots / 'home.png')
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'cannot create a link here ({exc.__class__.__name__})')
        page = Page(Stub(fail=True), self.root, 'http://localhost/', False, shots)
        held, why = page.do_shot('home', None)
        self.assertFalse(held)
        self.assertIn('link', why)
        self.assertEqual(target.read_bytes(), b'original')

    def test_shot_name_saves_inside_the_shots_folder(self):
        shots = self.root / 'shots'
        shots.mkdir()
        page = Page(Stub(), self.root, 'http://localhost/', False, shots)
        self.assertEqual(page.do_shot('home-1', None), (True, ''))
        self.assertEqual((shots / 'home-1.png').read_bytes(), b'PNG')

    def test_page_title_is_cut_at_200_characters(self):
        out = io.StringIO()
        with redirect_stdout(out):
            browser_check._audit(browser_check.Report(), FakePage(title='T' * 500))
        self.assertIn(f'     page says: title "{"T" * 200}"', out.getvalue().splitlines())

    def test_page_words_carry_the_page_says_label(self):
        out = io.StringIO()
        with redirect_stdout(out):
            held = browser_check._audit(browser_check.Report(), FakePage(cut=['Far "away"']))
        self.assertFalse(held)
        lines = out.getvalue().splitlines()
        self.assertTrue(any(line.startswith('     page says: title') for line in lines))
        self.assertIn('FAIL 360 px: page says it is cut off: "Far \\"away\\""', lines)

    def test_report_stays_under_20_kb(self):
        out = io.StringIO()
        with redirect_stdout(out):
            report = browser_check.Report()
            for _ in range(500):
                report.line('x' * 1000)
        text = out.getvalue()
        self.assertLess(len(text), browser_check.OUT_LIMIT + 200)
        self.assertIn('the rest of the report was left out', text)

    def test_browser_flags_hold_proxy_webrtc_and_resolver_policy(self):
        self.assertIn('--proxy-server=http://127.0.0.1:9', browser.FLAGS)
        self.assertIn('--proxy-bypass-list=<-loopback>;localhost;127.0.0.1;[::1]', browser.FLAGS)
        self.assertIn('--webrtc-ip-handling-policy=disable_non_proxied_udp', browser.FLAGS)
        self.assertIn('--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1', browser.FLAGS)

    def test_launch_passes_the_flags_to_the_browser(self):
        popen = mock.Mock(side_effect=OSError(2, 'gone'))
        with mock.patch.object(browser.subprocess, 'Popen', popen), self.assertRaises(browser.BrowserError):
            with browser.launch('C:/fake/chrome.exe', False):
                pass
        args = popen.call_args.args[0]
        for flag in browser.FLAGS:
            self.assertIn(flag, args)
        self.assertIn('--headless=new', args)


if __name__ == '__main__':
    unittest.main()
