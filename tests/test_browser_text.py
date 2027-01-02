"""Text matching in a real hidden browser: text split over tags, list items and cells, and text selectors on links and buttons.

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
    'text.html': HEAD + '<title>Text</title></head><body><p>Price ₹<span>12</span>.00</p>'
                        '<ul><li>Milk</li><li>Eggs</li></ul>'
                        '<table><tr><td>Bread</td><td>Tea</td></tr></table></body></html>',
    'link.html': HEAD + '<title>Link</title></head><body><a href="#done"><button id="b" '
                        "onclick=\"document.getElementById('r').textContent='Item added'\">Add item</button></a>"
                        '<p id="r"></p></body></html>',
    'two.html': HEAD + '<title>Two</title></head><body><button>Add item</button> <button>Add list</button></body></html>',
}
STEPS = {
    'text.json': [{'see': '₹12.00'}, {'see': 'Milk Eggs'}, {'not_see': 'MilkEggs'}, {'see': 'Bread Tea'}, {'not_see': 'BreadTea'}],
    'link.json': [{'click': 'text=Add'}, {'see': 'Item added'}],
    'two.json': [{'click': 'text=Add'}],
}


class TextMatching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if FOUND is None:
            skipped(__file__, 'SOLIS_TEST_NO_BROWSER is set' if OFF else 'no Chrome, Edge or Chromium is installed here')
            raise unittest.SkipTest('SOLIS_TEST_NO_BROWSER is set' if OFF else 'no Chrome, Edge or Chromium is installed here')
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
        """One hidden check in this process; returns (exit code, verdict per step number)."""
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(tempfile, 'tempdir', str(self.temp)):
            code = browser_cli.main(['check', page_arg, '--steps', steps], env=self.env)
        if code == 3:
            skipped(__file__, 'browser found but would not start')
            raise unittest.SkipTest('browser found but would not start')
        self.assertEqual(list(self.temp.glob('solis-browser-*')), [], 'a browser profile folder was left behind')
        self.report = out.getvalue()
        verdicts = {}
        for line in self.report.splitlines():
            parts = line.split(maxsplit=2)
            if len(parts) >= 2 and parts[0] in ('ok', 'FAIL') and parts[1].isdigit():
                verdicts[int(parts[1])] = (parts[0] == 'ok', line)
        return code, verdicts

    def test_text_split_by_tags_and_list_or_cell_text_is_seen(self):
        code, v = self.run_check('text.html', 'text.json')
        for n in range(1, 6):
            self.assertIn(n, v, f'no line for step {n}')
            self.assertTrue(v[n][0], v[n][1])
        self.assertEqual(code, 0, self.report)

    def test_text_selector_on_a_link_around_one_button_clicks_it(self):
        code, v = self.run_check('link.html', 'link.json')
        self.assertTrue(v[1][0], v[1][1])
        self.assertTrue(v[2][0], v[2][1])
        self.assertEqual(code, 0, self.report)

    def test_text_selector_with_two_separate_matches_fails_naming_both(self):
        code, v = self.run_check('two.html', 'two.json')
        self.assertFalse(v[1][0], v[1][1])
        self.assertIn('Add item', v[1][1])
        self.assertIn('Add list', v[1][1])
        self.assertEqual(code, 1, self.report)


if __name__ == '__main__':
    unittest.main()
