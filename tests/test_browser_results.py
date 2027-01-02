"""Results of a real hidden browser check: inputs, waits, scrolls, blocked requests, labels and the report text.

Skipped where no Chrome, Edge or Chromium is found, or when SOLIS_TEST_NO_BROWSER is set. The connection-lost test needs no browser."""
import contextlib, functools, http.server, io, json, os, re, socket, sys, tempfile, threading, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402
from browser_note import ran, skipped  # noqa: E402
from fake_devtools import FakeBrowser, handshake, read_frame, reply  # noqa: E402

from engine import browser, browser_cli  # noqa: E402
from engine.browser_check import CLOSED  # noqa: E402

OFF = os.environ.get('SOLIS_TEST_NO_BROWSER')
FOUND = None if OFF else browser.find(os.environ)
VIEW = '<meta name="viewport" content="width=device-width, initial-scale=1">'


def page(title, body, head='', vp=True):
    meta = VIEW if vp else ''
    return f'<!doctype html><html><head><meta charset="utf-8">{meta}<title>{title}</title>{head}</head><body>{body}</body></html>'


PAGES = {
    'form.html': page('Form', '''<style>.box{position:absolute;left:0;top:0;width:20px;height:20px;background:#eee}</style>
<label style="position:relative;display:inline-block;padding-left:28px"><input id="pc" type="checkbox"
style="position:absolute;left:0;top:0;width:20px;height:20px;margin:0;opacity:0"><span class="box"></span>Pick me</label>
<fieldset disabled><button id="inner" onclick="document.getElementById('r').textContent='Inner clicked'">Inner</button></fieldset>
<p><input id="d" type="date"> <input id="n" type="number" step="0.01"> <input id="money" value="₹12"></p><p id="r"></p>'''),
    'see.html': page('See', '''<select id="s"><option>Food</option><option selected>Rent</option></select>
<p style="opacity:0">Invisible words</p>''', head='<script>setTimeout(function(){document.body.insertAdjacentHTML("beforeend", "<p>Late text</p>")}, 100)</script>'),
    'noviewport.html': page('Phone', '<h1>Phone page</h1>', vp=False),
    'late-load.html': page('Late', '<p>Loaded</p>', head='<script>setTimeout(function(){throw new Error("late boom")}, 200)</script>'),
    'late-step.html': page('Step', '''<button id="go" onclick="setTimeout(function(){throw new Error('after step boom')}, 200)">Go</button>'''),
    'delayed.html': page('Delayed', '', head="<script>setTimeout(function(){document.body.insertAdjacentHTML('beforeend', '<p>Drawn late</p>')}, 1000)</script>"),
    'smooth.html': page('Smooth', '''<div style="height:4000px"></div><button id="far" onclick="document.getElementById('r').textContent='Far clicked'">Far</button><p id="r"></p>''',
                        head='<style>html{scroll-behavior:smooth}</style>'),
    'wait.html': page('Wait', '''<button id="go" disabled onclick="document.getElementById('r').textContent='Went'">Go</button>
<div id="cover" style="position:fixed;left:0;top:0;width:100%;height:100%;background:rgba(0,0,0,.3)"></div>
<input id="v" value=""><p id="r"></p>''', head="<script>setTimeout(function(){document.getElementById('go').disabled = false; document.getElementById('cover').remove(); document.getElementById('v').value = 'ready'}, 1000)</script>"),
    'cut.html': page('Cut', '''<a href="#main" style="position:absolute;left:-9999px">Skip to content</a><p id="main">Hello there</p>
<button style="position:absolute;left:300px;top:20px;width:120px">Far away</button>'''),
    'outside.html': page('Outside', '<p>Loaded with outside parts</p><img src="https://example.com/pic.png" alt="far">',
                         head='<style>@font-face{font-family:F;src:url(https://fonts.example.net/f.woff2)} p{font-family:F}</style>'),
    'fetch.html': page('Fetch', '<p>Works</p>', head="<script>fetch('http://localhost:PORT_HERE/nothing-here')</script>"),
    'nofav.html': page('No icon', '<p>No icon here</p>'),
    'labels.html': page('Labels', '''<button>Add item</button> <button>Address</button> <label>Save</label>
<button id="save" onclick="document.getElementById('r').textContent='Button saved'">Save</button><p id="r"></p>
<script>document.querySelector('label').onclick = function(){document.getElementById('r').textContent = 'Label saved'}</script>'''),
    'exact.html': page('Exact', '''<button onclick="document.getElementById('r').textContent='Exact added'">Add</button>
<button>Add item</button><p id="r"></p>'''),
}
STEPS = {
    'form.json': [{'fill': '#pc', 'value': 'x'}, {'click': '#pc'}, {'value': '#pc', 'is': 'checked'}, {'click': '#inner'},
                  {'fill': '#d', 'value': '31/12/2026'}, {'fill': '#d', 'value': '2026-12-31'}, {'value': '#d', 'is': '2026-12-31'},
                  {'fill': '#n', 'value': 'abc'}, {'fill': '#n', 'value': '12.50'}, {'value': '#n', 'is': '12.50'},
                  {'value': '#money', 'is': '99'}],
    'see.json': [{'see': 'Food'}, {'choose': '#s', 'value': 'Food'}, {'see': 'Food'}, {'see': 'Invisible words'},
                 {'not_see': 'Late text'}],
    'late-step.json': [{'click': '#go'}],
    'smooth.json': [{'click': '#far'}, {'see': 'Far clicked'}],
    'wait.json': [{'click': '#go'}, {'see': 'Went'}, {'value': '#v', 'is': 'ready'}],
    'labels.json': [{'click': 'text=Add'}, {'click': 'text=Save'}, {'see': 'Button saved'}, {'not_see': 'Label saved'}],
    'exact.json': [{'click': 'text=Add'}, {'see': 'Exact added'}],
}
ANSWERS = {'Target.getTargets': {'targetInfos': [{'type': 'page', 'targetId': 'T'}]},
           'Target.attachToTarget': {'sessionId': 'S'}, 'Page.navigate': {'frameId': 'F'},
           'Runtime.evaluate': {'result': {'objectId': 'W'}}}


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):  # the browser drops a socket at exit; that is not a failure here
        pass


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def verdicts(lines):
    """Step number -> (held, line) for every step line in the report."""
    found = {}
    for line in lines:
        m = re.match(r'(ok|FAIL)\s+(\d+) ', line)
        if m:
            found[int(m.group(2))] = (m.group(1) == 'ok', line)
    return found


def cut_before(method):
    """A fake browser that answers the page set-up, then drops the connection when `method` arrives."""
    def script(conn, received):
        handshake(conn)
        while True:
            msg = json.loads(read_frame(conn)[3])
            received.append(msg['method'])
            if msg['method'] == method:
                return
            conn.sendall(reply({'id': msg['id'], 'result': ANSWERS.get(msg['method'], {})}))
            if msg['method'] == 'Page.navigate':
                conn.sendall(reply({'method': 'Page.loadEventFired', 'params': {}, 'sessionId': 'S'}))
    return script


@contextlib.contextmanager
def fake_session(url):
    yield url, 'Chrome 157'


class Results(unittest.TestCase):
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
            (cls.root / name).write_text(text.replace('PORT_HERE', str(free_port())), encoding='utf-8')
        for name, steps in STEPS.items():
            (cls.root / name).write_text(json.dumps(steps), encoding='utf-8')
        kept = {k: v for k, v in os.environ.items() if not k.upper().startswith(('SOLIS', 'LEGION', 'CLAUDE'))}
        cls.env = {**kept, 'CLAUDE_PROJECT_DIR': str(cls.root), 'SOLIS_HOME': str(base / 'solis'),
                   'TEMP': str(cls.temp), 'TMP': str(cls.temp), 'TMPDIR': str(cls.temp)}
        cls.server = Server(('127.0.0.1', 0), functools.partial(Quiet, directory=str(cls.root)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def run_check(self, page_arg, steps=None):
        """One `solis browser check` in this process; returns (exit code, output lines)."""
        argv = ['check', page_arg] + (['--steps', steps] if steps else [])
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(tempfile, 'tempdir', str(self.temp)):
            code = browser_cli.main(argv, env=self.env)
        if code == 3:
            skipped(__file__, 'browser found but would not start')
            raise unittest.SkipTest('browser found but would not start')
        self.assertEqual(list(self.temp.glob('solis-browser-*')), [], 'a browser profile folder was left behind')
        return code, out.getvalue().splitlines()

    def expect(self, lines, held_by_step):
        v = verdicts(lines)
        for n, held in held_by_step.items():
            with self.subTest(step=n):
                self.assertIn(n, v, f'no line for step {n} in {lines}')
                self.assertEqual(v[n][0], held, v[n][1])

    def test_inputs_checkbox_date_number_and_money_text(self):
        code, lines = self.run_check('form.html', 'form.json')
        self.expect(lines, {1: False, 2: True, 3: True, 4: False, 5: False, 6: True, 7: True, 8: False, 9: True, 10: True, 11: False})
        v = verdicts(lines)
        self.assertIn('use click', v[1][1])
        self.assertIn('₹12', v[11][1])
        self.assertEqual(code, 1, lines)

    def test_see_looks_only_at_the_chosen_option_and_visible_text(self):
        code, lines = self.run_check('see.html', 'see.json')
        self.expect(lines, {1: False, 2: True, 3: True, 4: False, 5: False})
        self.assertEqual(code, 1, lines)

    def test_page_without_viewport_tag_fails_360_px_and_names_phones(self):
        code, lines = self.run_check('noviewport.html')
        self.assertEqual(code, 1, lines)
        self.assertTrue(any(line.startswith('FAIL') and 'phone' in line.lower() for line in lines), lines)

    def test_error_200_ms_after_load_makes_exit_1(self):
        code, lines = self.run_check('late-load.html')
        self.assertEqual(code, 1, lines)
        self.assertTrue(any('late boom' in line for line in lines), lines)

    def test_error_200_ms_after_last_step_makes_exit_1(self):
        code, lines = self.run_check('late-step.html', 'late-step.json')
        self.assertEqual(code, 1, lines)
        self.assertTrue(any('after step boom' in line for line in lines), lines)

    def test_content_drawn_1_second_after_load_is_not_blank(self):
        code, lines = self.run_check('delayed.html')
        self.assertEqual(code, 0, lines)
        self.assertIn('ok   page shows content', lines)

    def test_click_far_down_page_with_smooth_scroll_holds(self):
        code, lines = self.run_check('smooth.html', 'smooth.json')
        self.expect(lines, {1: True, 2: True})
        self.assertEqual(code, 0, lines)

    def test_click_waits_for_enable_and_overlay_and_value_waits_for_change(self):
        code, lines = self.run_check('wait.html', 'wait.json')
        self.expect(lines, {1: True, 2: True, 3: True})
        self.assertEqual(code, 0, lines)

    def test_skip_link_off_screen_is_not_cut_off_but_edge_button_is(self):
        code, lines = self.run_check('cut.html')
        self.assertEqual(code, 1, lines)
        self.assertTrue(any(line.endswith('cut off: "Far away"') for line in lines), lines)
        self.assertFalse(any('Skip' in line for line in lines), lines)

    def test_page_with_outside_font_and_image_works_and_lists_both_blocked(self):
        code, lines = self.run_check('outside.html')
        self.assertEqual(code, 0, lines)
        blocked = [line for line in lines if line.startswith('Blocked requests (not sent): ')]
        self.assertEqual(len(blocked), 1, lines)
        self.assertEqual(sorted(blocked[0].split(': ', 1)[1].split(', ')), ['example.com', 'fonts.example.net'], lines)

    def test_uncaught_fetch_error_makes_exit_1(self):
        code, lines = self.run_check('fetch.html')
        self.assertEqual(code, 1, lines)
        self.assertIn('Console errors (text from the page):', lines)

    def test_localhost_page_without_favicon_makes_exit_0(self):
        code, lines = self.run_check(f'http://localhost:{self.server.server_address[1]}/nofav.html')
        self.assertEqual(code, 0, lines)
        self.assertIn('Console errors: none', lines)

    def test_text_selector_names_ambiguous_matches_exact_wins_button_beats_label(self):
        code, lines = self.run_check('labels.html', 'labels.json')
        self.expect(lines, {1: False, 2: True, 3: True, 4: True})
        self.assertTrue('Add item' in verdicts(lines)[1][1] and 'Address' in verdicts(lines)[1][1], lines)
        self.assertEqual(code, 1, lines)

    def test_exact_text_selector_clicks_the_exact_match(self):
        code, lines = self.run_check('exact.html', 'exact.json')
        self.expect(lines, {1: True, 2: True})
        self.assertEqual(code, 0, lines)

    def test_localhost_address_with_nothing_running_says_to_start_the_app(self):
        code, lines = self.run_check(f'http://localhost:{free_port()}/')
        self.assertEqual(code, 1, lines)
        self.assertTrue(any('start the app' in line.lower() for line in lines), lines)


class ConnectionLost(unittest.TestCase):
    def test_connection_lost_mid_step_exits_1_with_one_plain_line(self):
        tmp = TempDir()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / 'project'
        root.mkdir()
        (root / 'p.html').write_text(page('Lost', '<button id="x">X</button>'), encoding='utf-8')
        (root / 'broken.json').write_text(json.dumps([{'click': '#x'}]), encoding='utf-8')
        env = {'CLAUDE_PROJECT_DIR': str(root), 'SOLIS_HOME': str(Path(tmp.name) / 'solis')}
        out = io.StringIO()
        with FakeBrowser(cut_before('Runtime.callFunctionOn')) as fake, redirect_stdout(out), \
                mock.patch.object(browser, 'find', return_value='C:/fake/chrome.exe'), \
                mock.patch.object(browser, 'launch', side_effect=lambda exe, watch: fake_session(fake.url)):
            code = browser_cli.main(['check', 'p.html', '--steps', 'broken.json'], env=env)
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 1, lines)
        self.assertNotIn('Traceback', out.getvalue())
        self.assertEqual(lines[1:], [CLOSED], lines)  # after the mode line, the one plain line and nothing else


if __name__ == '__main__':
    unittest.main()
