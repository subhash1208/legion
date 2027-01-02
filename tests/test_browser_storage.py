"""Real hidden browser: an app that loses its saved data still fails after reload and new tab; an app that saves on load is not loaded in a loop.

Skipped where no Chrome, Edge or Chromium is found, or when SOLIS_TEST_NO_BROWSER is set."""
import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402
from browser_note import ran, skipped  # noqa: E402

from engine import browser, browser_cli  # noqa: E402

OFF = os.environ.get('SOLIS_TEST_NO_BROWSER')
FOUND = None if OFF else browser.find(os.environ)
HEAD = '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
PAGES = {
    'lost.html': HEAD + '<title>Lost</title></head><body><button id="add" onclick="localStorage.setItem(\'rows\', \'Coffee\');'
                        'document.getElementById(\'list\').textContent = \'Coffee\'">Add</button><p id="list"></p>'
                        '<script>localStorage.clear(); document.getElementById(\'list\').textContent = '
                        'localStorage.getItem(\'rows\') || \'empty\';</script></body></html>',
    'visits.html': HEAD + '<title>Visits</title></head><body><p id="v"></p><script>var n = Number(localStorage.getItem(\'visits\') || 0) + 1;'
                          'localStorage.setItem(\'visits\', n); document.getElementById(\'v\').textContent = \'Visit \' + n;'
                          '</script></body></html>',
}
PAGES['once.html'] = HEAD + '<title>Once</title></head><body><button id="add" onclick="localStorage.setItem(\'rows\', \'Coffee\');' \
                            'document.getElementById(\'list\').textContent = \'Coffee\'">Add</button><p id="list"></p>' \
                            '<script>if (!localStorage.getItem(\'cleared\')) { localStorage.clear(); localStorage.setItem(\'cleared\', \'1\'); }' \
                            'document.getElementById(\'list\').textContent = localStorage.getItem(\'rows\') || \'empty\';</script></body></html>'
PAGES['unload.html'] = HEAD + '<title>Unload</title></head><body><button id="add" onclick="document.getElementById(\'list\').textContent = \'Coffee\'">' \
                              'Add</button><p id="list"></p><script>window.addEventListener(\'beforeunload\', function () { ' \
                              'localStorage.setItem(\'rows\', document.getElementById(\'list\').textContent); });' \
                              'document.getElementById(\'list\').textContent = localStorage.getItem(\'rows\') || \'empty\';</script></body></html>'
STEPS = {
    'lost.json': [{'click': 'text=Add'}, {'reload': True}, {'see': 'Coffee'}, {'new_tab': True}, {'see': 'Coffee'}],
    'once.json': [{'click': 'text=Add'}, {'reload': True}, {'see': 'Coffee'}, {'new_tab': True}, {'see': 'Coffee'}],
    'unload.json': [{'click': 'text=Add'}, {'reload': True}, {'see': 'Coffee'}, {'new_tab': True}, {'see': 'Coffee'}],
    'visits.json': [{'see': 'Visit 1'}, {'reload': True}, {'see': 'Visit 2'}, {'not_see': 'Visit 3'}, {'not_see': 'Visit 4'},
                    {'new_tab': True}, {'see': 'Visit 3'}, {'not_see': 'Visit 4'}, {'not_see': 'Visit 5'}],
}


PAGES['wipe.html'] = HEAD + '<title>Wipe</title></head><body><button id="add" onclick="localStorage.setItem(\'rows\', \'Coffee\'); ' \
                            'document.getElementById(\'list\').textContent = \'Coffee\'">Add</button><p id="list"></p>' \
                            '<script>window.addEventListener(\'beforeunload\', function () { localStorage.clear(); });' \
                            'document.getElementById(\'list\').textContent = localStorage.getItem(\'rows\') || \'empty\';</script></body></html>'
STEPS['wipe.json'] = [{'click': 'text=Add'}, {'reload': True}, {'see': 'Coffee'}]


class StorageApps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if FOUND is None:
            reason = 'SOLIS_TEST_NO_BROWSER is set' if OFF else 'no Chrome, Edge or Chromium is installed here'
            skipped(__file__, reason)
            raise unittest.SkipTest(reason)
        ran(__file__, FOUND)
        cls.tmp = TempDir()
        base = Path(cls.tmp.name)
        cls.root, cls.temp = base / 'project', base / 'temp'
        cls.root.mkdir()
        cls.temp.mkdir()
        for name, text in PAGES.items():
            (cls.root / name).write_text(text, encoding='utf-8')
        for name, steps in STEPS.items():
            (cls.root / name).write_text(json.dumps(steps), encoding='utf-8')
        kept = {k: v for k, v in os.environ.items() if not k.upper().startswith(('SOLIS', 'LEGION', 'CLAUDE'))}
        cls.env = {**kept, 'CLAUDE_PROJECT_DIR': str(cls.root), 'SOLIS_HOME': str(base / 'solis'),
                   'TEMP': str(cls.temp), 'TMP': str(cls.temp), 'TMPDIR': str(cls.temp)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_check(self, page_arg, steps):
        """One hidden check in this process; returns (exit code, verdict per step number, report text)."""
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(tempfile, 'tempdir', str(self.temp)):
            code = browser_cli.main(['check', page_arg, '--steps', steps], env=self.env)
        report = out.getvalue()
        if code == 3:
            skipped(__file__, 'browser found but would not start')
            raise unittest.SkipTest('browser found but would not start')
        self.assertEqual(list(self.temp.glob('solis-browser-*')), [], 'a browser profile folder was left behind')
        verdicts = {}
        for line in report.splitlines():
            parts = line.split(maxsplit=2)
            if len(parts) >= 2 and parts[0] in ('ok', 'FAIL') and parts[1].isdigit():
                verdicts[int(parts[1])] = (parts[0] == 'ok', line)
        return code, verdicts, report

    def test_app_that_loses_its_data_fails_after_reload_and_new_tab(self):
        code, v, report = self.run_check('lost.html', 'lost.json')
        self.assertTrue(v[1][0], report)
        self.assertFalse(v[3][0], report)
        self.assertFalse(v[5][0], report)
        self.assertEqual(code, 1, report)

    def test_app_that_saves_on_load_is_not_loaded_in_a_loop(self):
        code, v, report = self.run_check('visits.html', 'visits.json')
        for n in range(1, 10):
            self.assertIn(n, v, report)
            self.assertTrue(v[n][0], report)
        self.assertEqual(code, 0, report)

    def test_app_that_deletes_its_data_on_unload_still_fails_and_leaves_nothing_behind(self):
        code, v, report = self.run_check('wipe.html', 'wipe.json')
        self.assertTrue(v[1][0], report)
        self.assertFalse(v[3][0], report)
        self.assertEqual(code, 1, report)

    def test_app_that_clears_on_load_once_keeps_its_data_after_reload_and_new_tab(self):
        code, v, report = self.run_check('once.html', 'once.json')
        for n in range(1, 6):
            self.assertIn(n, v, report)
            self.assertTrue(v[n][0], report)
        self.assertEqual(code, 0, report)

    def test_app_that_saves_in_beforeunload_passes_its_see_steps(self):
        code, v, report = self.run_check('unload.html', 'unload.json')
        for n in range(1, 6):
            self.assertIn(n, v, report)
            self.assertTrue(v[n][0], report)
        self.assertEqual(code, 0, report)


if __name__ == '__main__':
    unittest.main()
