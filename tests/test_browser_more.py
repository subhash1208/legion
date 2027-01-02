"""Real hidden browser: timed removals, closed details, late cut-off buttons, text in boxes and canvases, labels, clipped menus, viewport width.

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
    'rows.html': HEAD + '<title>Rows</title></head><body><table><tr><td>Tea</td><td><button onclick="var r=this.closest(\'tr\');'
                        'setTimeout(function(){r.remove()},500)">Delete</button></td></tr></table>'
                        '<button id="save" onclick="setTimeout(function(){document.getElementById(\'late\').textContent=\'Saved ok\'},100)">'
                        'Save</button><p id="late"></p></body></html>',
    'details.html': HEAD + '<title>Details</title></head><body><details><summary>More</summary><p>Hidden note</p>'
                           'Direct words</details></body></html>',
    'late-cut.html': HEAD + '<title>Late</title></head><body><p>Hi</p><script>setTimeout(function(){var b=document.createElement("button");'
                            'b.textContent="Far away";b.style.cssText="position:absolute;left:300px;top:20px;width:120px";'
                            'document.body.appendChild(b)},1000)</script></body></html>',
    'text.html': HEAD + '<title>Text</title></head><body><p>Price ₹<b style="display:inline-flex">12</b></p>'
                        '<canvas>Canvas words</canvas><video>Video words</video><textarea>Area words</textarea></body></html>',
    'label.html': HEAD + '<title>Label</title></head><body><label for="n">Name</label> <input id="n" type="text"></body></html>',
    'menu.html': HEAD + '<title>Menu</title></head><body><div style="overflow:hidden;width:100%;position:relative">'
                        '<nav style="position:absolute;left:400px;top:20px"><button>Menu item</button></nav></div>'
                        '<p>Main</p></body></html>',
    'width.html': '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=1024">'
                  '<title>Wide</title></head><body><p>Wide viewport</p></body></html>',
}
STEPS = {
    'rows.json': [{'click': 'text=Delete'}, {'not_see': 'Tea'}, {'click': '#save'}, {'not_see': 'Saved ok'}],
    'details.json': [{'see': 'Hidden note'}, {'not_see': 'Hidden note'}, {'see': 'Direct words'}, {'not_see': 'Direct words'},
                     {'click': 'text=More'}, {'see': 'Hidden note'}],
    'text.json': [{'see': '₹12'}, {'not_see': 'Canvas words'}, {'not_see': 'Video words'}, {'not_see': 'Area words'}],
    'label.json': [{'fill': 'text=Name', 'value': 'Ada'}, {'value': '#n', 'is': 'Ada'}],
}


def verdicts(out):
    found = {}
    for line in out.splitlines():
        parts = line.split(maxsplit=2)
        if len(parts) >= 2 and parts[0] in ('ok', 'FAIL') and parts[1].isdigit():
            found[int(parts[1])] = (parts[0] == 'ok', line)
    return found


class MoreChecks(unittest.TestCase):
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
        """One hidden check in this process; returns (exit code, output text)."""
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(tempfile, 'tempdir', str(self.temp)):
            code = browser_cli.main(['check', *argv], env=self.env)
        if code == 3:
            skipped(__file__, 'browser found but would not start')
            raise unittest.SkipTest('browser found but would not start')
        self.assertEqual(list(self.temp.glob('solis-browser-*')), [], 'a browser profile folder was left behind')
        self.report = out.getvalue()
        return code, self.report

    def steps(self, page, steps, held_by_step):
        code, text = self.run_check(page, '--steps', steps)
        v = verdicts(text)
        for n, held in held_by_step.items():
            with self.subTest(step=n):
                self.assertIn(n, v, text)
                self.assertEqual(v[n][0], held, v[n][1])
        return code

    def test_timed_row_removal_holds_and_text_appearing_after_click_fails_not_see(self):
        self.steps('rows.html', 'rows.json', {1: True, 2: True, 3: True, 4: False})

    def test_closed_details_hide_text_and_a_summary_click_opens_it(self):
        self.steps('details.html', 'details.json', {1: False, 2: True, 3: False, 4: True, 5: True, 6: True})

    def test_text_in_inline_flex_counts_and_canvas_video_textarea_text_does_not(self):
        self.assertEqual(self.steps('text.html', 'text.json', {1: True, 2: True, 3: True, 4: True}), 0, self.report)

    def test_fill_with_text_selector_on_a_label_fills_its_field(self):
        self.steps('label.html', 'label.json', {1: True, 2: True})

    def test_button_cut_off_1_second_after_load_fails_360_px_audit(self):
        code, text = self.run_check('late-cut.html')
        self.assertEqual(code, 1, self.report)
        self.assertTrue(any(line.endswith('cut off: "Far away"') for line in text.splitlines()), text)

    def test_closed_menu_parked_off_the_right_edge_is_not_listed(self):
        code, text = self.run_check('menu.html')
        self.assertFalse(any('Menu item' in line for line in text.splitlines()), text)

    def test_viewport_width_1024_fails_with_not_set_up_for_phones(self):
        code, text = self.run_check('width.html')
        self.assertEqual(code, 1, self.report)
        self.assertTrue(any(line.startswith('FAIL') and 'not set up for phones' in line for line in text.splitlines()), text)


if __name__ == '__main__':
    unittest.main()
