"""A real hidden browser on this computer: app steps, the audit, blocked requests, tabs, dialogs and clean-up.

Skipped where no Chrome, Edge or Chromium is found, or when SOLIS_TEST_NO_BROWSER is set."""
import functools, http.server, io, json, os, socket, subprocess, sys, tempfile, threading, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402
from browser_note import ran, skipped  # noqa: E402

from engine import browser, browser_cli  # noqa: E402
from engine.browser_storage import CHANGED, LATE, RELOADED  # noqa: E402

OFF = os.environ.get('SOLIS_TEST_NO_BROWSER')
FOUND = None if OFF else browser.find(os.environ)
REASON = 'SOLIS_TEST_NO_BROWSER is set' if OFF else 'no Chrome, Edge or Chromium is installed here'
REAL_POPEN = subprocess.Popen

APP = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Expenses</title></head><body>
<h1>Expenses</h1>
<label for="name">Item</label> <input id="name" type="text">
<label for="amount">Amount</label> <input id="amount" type="number" step="0.01">
<button id="add" onclick="add()">Add</button>
<ul id="list"></ul>
<p>Total: <span id="total">0.00</span></p>
<p id="warn" hidden>Over the limit of 100</p>
<script>
let rows = JSON.parse(localStorage.getItem('rows') || '[]');
function draw() {
  document.getElementById('list').innerHTML = rows.map((r, i) =>
    '<li>' + r.name + ' ' + r.amount + ' <button onclick="del(' + i + ')">Delete</button></li>').join('');
  const total = rows.reduce((s, r) => s + Number(r.amount), 0);
  document.getElementById('total').textContent = total.toFixed(2);
  document.getElementById('warn').hidden = total <= 100;
}
function add() {
  const name = document.getElementById('name');
  const amount = document.getElementById('amount').value;
  if (!name.value.trim() || !amount) return;
  rows.push({ name: name.value.trim(), amount });
  name.value = '';
  localStorage.setItem('rows', JSON.stringify(rows));
  draw();
}
function del(i) {
  if (confirm('Delete this row?')) { rows.splice(i, 1); localStorage.setItem('rows', JSON.stringify(rows)); draw(); }
}
draw();
</script></body></html>
"""
PAGES = {
    'blank.html': '<!doctype html><html><head><title>Empty</title></head><body></body></html>',
    'console.html': '<!doctype html><html><head><title>Console</title></head><body><p>Hello</p>'
                    '<script>console.error("boom from page");</script></body></html>',
    'cut.html': '<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">'
                '<title>Cut</title></head><body><p>Hello there</p>'
                '<button style="position:absolute;left:300px;top:20px;width:120px">Far away</button></body></html>',
    'outside.html': '<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">'
                    '<title>Pictures</title></head><body><h1>Pictures</h1>'
                    '<img src="https://example.com/pic.png" alt="far"><p>Loaded</p></body></html>',
    'app.html': APP,
}
HOLD = [{'fill': '#name', 'value': 'Coffee'}, {'fill': '#amount', 'value': '12.50'}, {'click': 'text=Add'},
        {'see': 'Coffee'}, {'see': 'Total: 12.50'}, {'not_see': 'Over the limit'},
        {'fill': '#name', 'value': 'Rent'}, {'fill': '#amount', 'value': '100'}, {'click': 'text=Add'},
        {'see': 'Over the limit of 100'}, {'see': 'Total: 112.50'}, {'value': '#name', 'is': ''},
        {'reload': True}, {'see': 'Rent'}, {'see': 'Total: 112.50'}, {'press': 'Tab'}, {'shot': 'done'}]
FAIL = [{'fill': '#name', 'value': 'Coffee'}, {'fill': '#amount', 'value': '12.50'}, {'click': 'text=Add'},
        {'see': 'Total: 99.99'}, {'see': 'Coffee'}]
TABS = [{'fill': '#name', 'value': 'Coffee'}, {'fill': '#amount', 'value': '2'}, {'click': 'text=Add'},
        {'new_tab': True}, {'see': 'Coffee'}, {'tab': 1}, {'see': 'Coffee'}]
DIALOG = [{'fill': '#name', 'value': 'Tea'}, {'fill': '#amount', 'value': '3'}, {'click': 'text=Add'},
          {'dialog': 'dismiss'}, {'click': 'text=Delete'}, {'see': 'Tea'},
          {'dialog': 'accept'}, {'click': 'text=Delete'}, {'not_see': 'Tea'}]


REACH = """<!doctype html><html><head><meta charset="utf-8"><title>Reach</title></head><body><p>Reach test</p>
<script>
const ADDR = 'ADDR_HERE', TCP = 'TCP_HERE', UDP = 'UDP_HERE';
fetch('http://' + ADDR + ':' + TCP + '/fetch').catch(() => {});
new Image().src = 'http://' + ADDR + ':' + TCP + '/pic.png';
try { new WebSocket('ws://' + ADDR + ':' + TCP + '/ws').onerror = () => {}; } catch (e) {}
const a = new RTCPeerConnection({ iceServers: [] }), b = new RTCPeerConnection({ iceServers: [] });
a.createDataChannel('probe');
a.onicecandidate = (e) => { if (e.candidate) b.addIceCandidate(e.candidate).catch(() => {}); };
b.onicecandidate = (e) => { if (e.candidate) a.addIceCandidate(e.candidate).catch(() => {}); };
(async () => {
  try {
    await a.setLocalDescription(await a.createOffer());
    await b.setRemoteDescription(a.localDescription);
    await b.setLocalDescription(await b.createAnswer());
    await a.setRemoteDescription(b.localDescription);
    a.addIceCandidate({ candidate: 'candidate:1 1 udp 2130706431 ' + ADDR + ' ' + UDP + ' typ host', sdpMid: '0', sdpMLineIndex: 0 }).catch(() => {});
  } catch (e) {}
  setTimeout(() => document.body.insertAdjacentHTML('beforeend', '<p>probes sent</p>'), 2000);
})();
</script></body></html>
"""


def own_address():
    """This computer's address on its network, or None when it has none but loopback (no packet is sent)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(('10.255.255.255', 1))
        addr = probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()
    return None if not addr or addr.startswith('127.') else addr


class SpyPopen(REAL_POPEN):
    """Popen that remembers each process it starts, so the test can see it is gone afterwards."""
    started = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        SpyPopen.started.append(self)


class RealBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if FOUND is None:
            skipped(__file__, REASON)
            raise unittest.SkipTest(REASON)
        cls.tmp = TempDir()
        base = Path(cls.tmp.name)
        cls.root, cls.temp = base / 'project', base / 'temp'
        cls.root.mkdir()
        cls.temp.mkdir()
        for name, text in PAGES.items():
            (cls.root / name).write_text(text, encoding='utf-8')
        for name, steps in (('hold.json', HOLD), ('fail.json', FAIL), ('tabs.json', TABS), ('dialog.json', DIALOG)):
            (cls.root / name).write_text(json.dumps(steps), encoding='utf-8')
        kept = {k: v for k, v in os.environ.items() if not k.upper().startswith(('SOLIS', 'LEGION', 'CLAUDE'))}
        cls.env = {**kept, 'CLAUDE_PROJECT_DIR': str(cls.root), 'SOLIS_HOME': str(base / 'solis'),
                   'TEMP': str(cls.temp), 'TMP': str(cls.temp), 'TMPDIR': str(cls.temp)}
        cls.probe = cls._run('check', 'blank.html')  # also the blank-page test
        if cls.probe[0] == 3:
            lines = cls.probe[1]
            cls.tmp.cleanup()
            reason = ' '.join(lines) or 'the browser could not start in this environment'
            skipped(__file__, f'browser found but would not start: {reason}')
            raise unittest.SkipTest(reason)
        ran(__file__, FOUND)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def _run(cls, *argv):
        """One `solis browser` run with the browser class spied on and the temp folder set; returns (code, lines, started, errors)."""
        out, err = io.StringIO(), io.StringIO()
        SpyPopen.started.clear()
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(browser.subprocess, 'Popen', SpyPopen), \
                mock.patch.object(tempfile, 'tempdir', str(cls.temp)):
            code = browser_cli.main(list(argv), env=cls.env)
        return code, out.getvalue().splitlines(), list(SpyPopen.started), err.getvalue()

    def check(self, *argv):
        """Run one check, then assert the browser it started has exited and its profile folder is gone."""
        code, lines, started, errors = self._run(*argv)
        self.assertTrue(started, 'no browser process was started')
        self.assertTrue(all(p.poll() is not None for p in started), 'a browser process is still running')
        self.assertEqual(list(self.temp.glob('solis-browser-*')), [], 'a browser profile folder was left behind')
        self.assertNotIn('could not delete', errors)
        for line in lines:  # GitHub's log shows these even when the test passes
            if line.strip().startswith((LATE, RELOADED, CHANGED)):
                print(f'[browser tests] {line.strip()}', file=sys.stderr, flush=True)
        return code, lines

    def test_blank_page_is_a_failure_and_the_run_is_cleaned_up(self):
        code, lines, started, errors = self.probe
        self.assertEqual(code, 1, lines)
        self.assertTrue(lines[0].startswith('Testing in a hidden browser'))
        self.assertIn('FAIL page is blank: nothing is visible', lines)
        self.assertIn('Console errors: none', lines)
        self.assertRegex(lines[-1], r'^Checked in (Chrome|Edge|Chromium) \d+ \(hidden window\), 1280x800 and 360x740$')
        self.assertTrue(all(p.poll() is not None for p in started))
        self.assertEqual(list(self.temp.glob('solis-browser-*')), [])
        self.assertNotIn('could not delete', errors)

    def test_steps_that_hold_exit_0(self):
        code, lines = self.check('check', 'app.html', '--steps', 'hold.json')
        self.assertEqual(code, 0, lines)
        self.assertFalse([line for line in lines if line.startswith('FAIL')])
        self.assertEqual(len([line for line in lines if line.startswith('ok  ')]), len(HOLD))

    def test_steps_that_fail_exit_1_and_later_steps_still_run(self):
        code, lines = self.check('check', 'app.html', '--steps', 'fail.json')
        self.assertEqual(code, 1, lines)
        self.assertTrue(any(line.startswith('FAIL 4 see "Total: 99.99"') for line in lines))
        self.assertIn('ok   5 see "Coffee"', lines)

    def test_console_error_fails_the_check(self):
        code, lines = self.check('check', 'console.html')
        self.assertEqual(code, 1, lines)
        self.assertIn('Console errors (text from the page):', lines)
        self.assertIn('  - boom from page', lines)

    def test_cut_off_button_at_360_px_is_listed(self):
        code, lines = self.check('check', 'cut.html')
        self.assertEqual(code, 1, lines)
        self.assertTrue(any(line.endswith('cut off: "Far away"') for line in lines), lines)

    def test_outside_image_is_blocked_and_listed(self):
        code, lines = self.check('check', 'outside.html')
        self.assertEqual(code, 0, lines)
        self.assertIn('Blocked requests (not sent): example.com', lines)

    def test_two_tabs_share_storage(self):
        for run in range(5):  # one new check each: a run that shows old data in the second tab fails here
            with self.subTest(run=run):
                code, lines = self.check('check', 'app.html', '--steps', 'tabs.json')
                self.assertEqual(code, 0, lines)
                self.assertFalse([line for line in lines if line.startswith('FAIL')])

    def test_dialogs_are_dismissed_then_accepted_and_reported(self):
        code, lines = self.check('check', 'app.html', '--steps', 'dialog.json')
        self.assertEqual(code, 0, lines)
        self.assertTrue(any('was dismissed' in line for line in lines), lines)
        self.assertTrue(any('was accepted' in line for line in lines), lines)

    def test_page_reaches_nothing_outside_this_computer(self):
        addr = own_address()
        if addr is None:
            self.skipTest('this computer has no address other than loopback')
        tcp = socket.create_server((addr, 0))
        tcp.settimeout(2.0)
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.bind((addr, 0))
        udp.settimeout(2.0)
        self.addCleanup(tcp.close)
        self.addCleanup(udp.close)
        page = REACH.replace('ADDR_HERE', addr).replace('TCP_HERE', str(tcp.getsockname()[1]))
        (self.root / 'reach.html').write_text(page.replace('UDP_HERE', str(udp.getsockname()[1])), encoding='utf-8')
        (self.root / 'reach-steps.json').write_text('[{"see": "probes sent"}]', encoding='utf-8')
        _, lines = self.check('check', 'reach.html', '--steps', 'reach-steps.json')
        self.assertIn('ok   1 see "probes sent"', lines)
        self.assertTrue(any(line.startswith('Blocked requests (not sent):') and addr in line for line in lines), lines)
        connections, packets = [], []
        while (got := self._try(tcp.accept)) is not None:
            connections.append(got[1])
            got[0].close()
        while (got := self._try(lambda: udp.recvfrom(2048))) is not None:
            packets.append(got[1])
        self.assertEqual((connections, packets), ([], []), 'something on this computer was reached from the page')

    @staticmethod
    def _try(call):
        """The call's result, or None when nothing arrived in time."""
        try:
            return call()
        except socket.timeout:
            return None

    def test_localhost_page_still_loads(self):
        (self.root / 'ok.html').write_text('<meta name="viewport" content="width=device-width, initial-scale=1"><p>Local page works</p>',
                                           encoding='utf-8')

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(self.root)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        code, lines = self.check('check', f'http://localhost:{server.server_address[1]}/ok.html')
        self.assertEqual(code, 0, lines)
        self.assertIn('ok   page shows content', lines)
        self.assertIn('Blocked requests: none', lines)


if __name__ == '__main__':
    unittest.main()
