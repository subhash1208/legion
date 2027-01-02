"""Real hidden browser: display:contents wrappers, visibility inheritance and same-text buttons, one hidden.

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
    'wrap.html': HEAD + '<title>Wrap</title></head><body><div style="display:contents">Wrapped text '
                        '<button id="w" onclick="document.getElementById(\'r\').textContent=\'Wrapped clicked\'">Wrapped</button>'
                        '</div><p id="r"></p></body></html>',
    'wrapcut.html': HEAD + '<title>Cut</title></head><body><div style="display:contents">'
                           '<button style="position:absolute;left:300px;top:20px;width:120px">Far away</button></div>'
                           '</body></html>',
    'vis.html': HEAD + '<title>Vis</title></head><body><div style="visibility:hidden">Parent words'
                       '<span style="visibility:visible">Child words</span></div></body></html>',
    'dup.html': HEAD + '<title>Dup</title></head><body>'
                       '<button style="visibility:hidden" onclick="document.getElementById(\'r\').textContent=\'Hidden clicked\'">Save</button>'
                       '<button onclick="document.getElementById(\'r\').textContent=\'Visible clicked\'">Save</button>'
                       '<p id="r"></p></body></html>',
}
STEPS = {
    'wrap.json': [{'see': 'Wrapped text'}, {'click': '#w'}, {'see': 'Wrapped clicked'}],
    'vis.json': [{'see': 'Child words'}, {'see': 'Parent words'}],
    'dup.json': [{'click': 'text=Save'}, {'see': 'Visible clicked'}],
}


class Visibility(unittest.TestCase):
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

    def run_check(self, *argv):
        """One hidden check in this process; returns (exit code, output lines)."""
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(tempfile, 'tempdir', str(self.temp)):
            code = browser_cli.main(['check', *argv], env=self.env)
        if code == 3:
            skipped(__file__, 'browser found but would not start')
            raise unittest.SkipTest('browser found but would not start')
        self.assertEqual(list(self.temp.glob('solis-browser-*')), [], 'a browser profile folder was left behind')
        return code, out.getvalue().splitlines()

    def verdicts(self, lines):
        found = {}
        for line in lines:
            parts = line.split(maxsplit=2)
            if len(parts) >= 2 and parts[0] in ('ok', 'FAIL') and parts[1].isdigit():
                found[int(parts[1])] = (parts[0] == 'ok', line)
        return found

    def test_display_contents_wrapper_text_and_button_work_and_cut_button_still_fails(self):
        code, lines = self.run_check('wrap.html', '--steps', 'wrap.json')
        v = self.verdicts(lines)
        for n in (1, 2, 3):
            self.assertIn(n, v, lines)
            self.assertTrue(v[n][0], v[n][1])
        self.assertEqual(code, 0, lines)
        code, lines = self.run_check('wrapcut.html')
        self.assertEqual(code, 1, lines)
        self.assertTrue(any(line.endswith('cut off: "Far away"') for line in lines), lines)

    def test_visible_child_of_hidden_parent_is_seen_and_parent_text_is_not(self):
        code, lines = self.run_check('vis.html', '--steps', 'vis.json')
        v = self.verdicts(lines)
        self.assertTrue(v[1][0], v[1][1])
        self.assertFalse(v[2][0], v[2][1])
        self.assertEqual(code, 1, lines)

    def test_text_selector_clicks_the_visible_one_of_two_same_text_buttons(self):
        code, lines = self.run_check('dup.html', '--steps', 'dup.json')
        v = self.verdicts(lines)
        self.assertTrue(v[1][0], v[1][1])
        self.assertTrue(v[2][0], v[2][1])
        self.assertEqual(code, 0, lines)


if __name__ == '__main__':
    unittest.main()
