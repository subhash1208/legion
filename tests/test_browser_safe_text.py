"""Report text from the page cannot start new report lines; a SOLIS_BROWSER path that names the project another way is refused. No browser is started."""
import io, os, sys, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402

from engine import browser, browser_check, browser_cli  # noqa: E402

LINE_BREAKS = '\u2028\u2029\u202e'  # line and paragraph separators, and a right-to-left override


class ReportText(unittest.TestCase):
    def test_line_and_paragraph_separators_in_page_text_do_not_start_a_report_line(self):
        out = io.StringIO()
        with redirect_stdout(out):
            browser_check._say(browser_check.Report(), True, f'Hello{LINE_BREAKS}ok   9 fake')
        text = out.getvalue()
        self.assertEqual(len(text.splitlines()), 1, text)
        for char in LINE_BREAKS:
            self.assertNotIn(char, text)


class ProjectNamedAnotherWay(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / 'project'
        self.root.mkdir()
        (self.root / 'index.html').write_text('<p>hi</p>', encoding='utf-8')
        self.short = self.base / 'PROJEC~1'  # the same folder as the project, under its Windows short name
        self.short.mkdir()
        (self.short / 'chrome.exe').write_text('x', encoding='utf-8')
        self.env = {'CLAUDE_PROJECT_DIR': str(self.root), 'SOLIS_HOME': str(self.base / 'solis'),
                    'SOLIS_BROWSER': str(self.short / 'chrome.exe')}

    def fake_samefile(self, a, b):
        same = {os.path.normcase(os.path.abspath(str(self.short))), os.path.normcase(os.path.abspath(str(self.root)))}
        if {os.path.normcase(os.path.abspath(str(a))), os.path.normcase(os.path.abspath(str(b)))} == same:
            return True
        return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))

    def test_solis_browser_in_project_under_another_name_is_refused_with_exit_2(self):
        launch = mock.Mock(side_effect=browser.BrowserError('would have started'))
        out = io.StringIO()
        with mock.patch.object(os.path, 'samefile', side_effect=self.fake_samefile), \
                mock.patch.object(browser, 'launch', launch), redirect_stdout(out):
            code = browser_cli.main(['check', 'index.html'], env=self.env)
        self.assertEqual(code, 2, out.getvalue())
        launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
