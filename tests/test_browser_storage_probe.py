"""Measuring probe, not a pass/fail test: how long a saved value takes to reach a new tab or a reload in another tab.

It prints one "[browser tests] probe ..." line per round to stderr and never fails on the numbers. Skipped where no browser is found."""
import functools, http.server, json, os, sys, threading, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402
from browser_note import ran, skipped  # noqa: E402

from engine import browser  # noqa: E402
from engine.browser_ws import Cdp, CdpError  # noqa: E402

OFF = os.environ.get('SOLIS_TEST_NO_BROWSER')
FOUND = None if OFF else browser.find(os.environ)
PAGE = '<!doctype html><html><head><meta charset="utf-8"><title>Probe</title></head><body><p>probe</p></body></html>'
LIMIT, PERIOD = 8.0, 0.25  # seconds to wait for the value; seconds between reloads
ROUNDS = [('cold tab', 0, 4), ('cold reload', 0, 4), ('warm tab', 3, 2), ('warm reload', 3, 2), ('second save', 0, 2)]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):  # the browser drops a socket at exit; that is not a failure here
        pass


def say(text):
    print(f'[browser tests] probe {text}', file=sys.stderr, flush=True)


def fmt(secs):
    return 'never' if secs is None else f'{secs:.2f} s'


def load(cdp, session, start):
    cdp.forget()
    start()
    cdp.wait('Page.loadEventFired', session, timeout=10)


def open_tab(cdp, url):
    target = cdp.call('Target.createTarget', {'url': 'about:blank'})['targetId']
    session = cdp.call('Target.attachToTarget', {'targetId': target, 'flatten': True})['sessionId']
    cdp.call('Page.enable', {}, session)
    load(cdp, session, lambda: cdp.call('Page.navigate', {'url': url}, session))
    return session


def evaluate(cdp, session, script):
    return cdp.call('Runtime.evaluate', {'expression': script, 'returnByValue': True}, session).get('result', {}).get('value')


def write(cdp, session, key, value):
    evaluate(cdp, session, f'localStorage.setItem({json.dumps(key)}, {json.dumps(value)})')


def read(cdp, session, key):
    return evaluate(cdp, session, f'localStorage.getItem({json.dumps(key)})')


def wait_for(cdp, session, key, value, start, reload_each):
    """Seconds from start until the tab holds value, reloading it every PERIOD after the first read; None after LIMIT."""
    first = True
    while True:
        began = time.monotonic()
        if reload_each and not first:
            load(cdp, session, lambda: cdp.call('Page.reload', {}, session))
        first = False
        if read(cdp, session, key) == value:
            return time.monotonic() - start
        elapsed = time.monotonic() - start
        if elapsed >= LIMIT:
            return None
        time.sleep(max(0.0, PERIOD - (time.monotonic() - began)))


class SavedDataProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if FOUND is None:
            reason = 'SOLIS_TEST_NO_BROWSER is set' if OFF else 'no Chrome, Edge or Chromium is installed here'
            skipped(__file__, reason)
            raise unittest.SkipTest(reason)
        ran(__file__, FOUND)
        cls.tmp = TempDir()
        cls.root = Path(cls.tmp.name)
        (cls.root / 'probe.html').write_text(PAGE, encoding='utf-8')
        cls.server = Server(('127.0.0.1', 0), functools.partial(Quiet, directory=str(cls.root)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('SOLIS', 'LEGION', 'CLAUDE'))}

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def round(self, scheme, url, kind, pause):
        """One fresh profile: the save, then the measure for this kind; never raises on the numbers."""
        with browser.launch(FOUND, False) as (ws, _label):
            cdp = Cdp(ws, time.monotonic() + 120)
            try:
                if not hasattr(self, 'version'):
                    self.version = cdp.call('Browser.getVersion').get('product', 'unknown')
                    say(f'browser {self.version}')
                s1 = open_tab(cdp, url)
                time.sleep(pause)
                if kind == 'second save':
                    write(cdp, s1, 'k', 'first')
                    s2 = open_tab(cdp, url)
                    wait_for(cdp, s2, 'k', 'first', time.monotonic(), True)  # the first value reaches the second tab
                    start = time.monotonic()
                    write(cdp, s1, 'k2', 'second')
                    secs = wait_for(cdp, s2, 'k2', 'second', start, True)
                    say(f'{kind} {scheme}: {fmt(secs)}, first tab keeps it: {"yes" if read(cdp, s1, "k2") == "second" else "no"}')
                elif kind.endswith('reload'):
                    start = time.monotonic()
                    write(cdp, s1, 'k', 'v')
                    load(cdp, s1, lambda: cdp.call('Page.reload', {}, s1))
                    secs = wait_for(cdp, s1, 'k', 'v', start, True)
                    say(f'{kind} {scheme}: {fmt(secs)}, same tab reloaded')
                else:
                    start = time.monotonic()
                    write(cdp, s1, 'k', 'v')
                    s2 = open_tab(cdp, url)
                    secs = wait_for(cdp, s2, 'k', 'v', start, True)
                    keeps = read(cdp, s1, 'k') == 'v'
                    say(f'{kind} {scheme}: {fmt(secs)}, first tab keeps it: {"yes" if keeps else "no"}')
            except CdpError as exc:
                say(f'{kind} {scheme}: error: {exc}')
            finally:
                cdp.close()

    def test_measure_saved_data_timing(self):
        file_url = (self.root / 'probe.html').as_uri()
        local_url = f'http://localhost:{self.server.server_address[1]}/probe.html'
        for kind, pause, count in ROUNDS:
            for _ in range(count):
                self.round('file', file_url, kind, pause)
        for kind, pause, _count in ROUNDS:  # once on http://localhost
            self.round('localhost', local_url, kind, pause)


if __name__ == '__main__':
    unittest.main()
