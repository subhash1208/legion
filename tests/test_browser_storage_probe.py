"""Temporary measuring probe, not a pass/fail test: does a save made through engine.browser_page.Page reach a second tab?

Each round starts a fresh hidden browser, saves through the real Page (fill and click), then opens a second tab with plain
calls and reloads it for 3 s if the value is missing. Prints "[browser tests] probe ..." lines only; never fails on the numbers."""
import concurrent.futures, functools, http.server, json, os, sys, threading, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402
from browser_note import ran, skipped  # noqa: E402

from engine import browser  # noqa: E402
from engine.browser_page import Page  # noqa: E402
from engine.browser_ws import Cdp, CdpError  # noqa: E402

OFF = os.environ.get('SOLIS_TEST_NO_BROWSER')
FOUND = None if OFF else browser.find(os.environ)
PAGE = ('<!doctype html><html><head><meta charset="utf-8"><title>Save</title></head><body><input id="name" type="text">'
        '<button id="save" onclick="localStorage.setItem(\'rows\', JSON.stringify([document.getElementById(\'name\').value]))">'
        'Save</button></body></html>')
VARIANTS = ['A', 'B', 'C', 'D', 'E']
PER_VARIANT, ROUNDS_TIME, PARALLEL, LOSS_WAIT, STEP = 20, 150.0, 3, 3.0, 0.5
LOCK = threading.Lock()


def say(text):
    with LOCK:
        print(f'[browser tests] probe {text}', file=sys.stderr, flush=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):  # the browser drops a socket at exit; that is not a failure here
        pass


class NoTargetsCdp(Cdp):
    """Variant B: the browser's own start tab is not listed, so Page creates its first tab itself."""

    def call(self, method, params=None, session=None, timeout=10.0):
        if method == 'Target.getTargets':
            return {'targetInfos': []}
        return super().call(method, params, session, timeout)


class NoFetchCdp(Cdp):
    """Variant D: Page does not enable request interception."""

    def call(self, method, params=None, session=None, timeout=10.0):
        if method == 'Fetch.enable':
            return {}
        return super().call(method, params, session, timeout)


def load(cdp, session, start):
    cdp.forget()
    start()
    cdp.wait('Page.loadEventFired', session, timeout=10)


def plain_open(cdp, url):
    """A second tab with plain calls; returns (session, target id)."""
    target = cdp.call('Target.createTarget', {'url': 'about:blank'})['targetId']
    session = cdp.call('Target.attachToTarget', {'targetId': target, 'flatten': True})['sessionId']
    cdp.call('Page.enable', {}, session)
    load(cdp, session, lambda: cdp.call('Page.navigate', {'url': url}, session))
    return session, target


def evaluate(cdp, session, script):
    return cdp.call('Runtime.evaluate', {'expression': script, 'returnByValue': True}, session).get('result', {}).get('value')


def rows(cdp, session):
    return evaluate(cdp, session, "localStorage.getItem('rows')")


def reload_until(cdp, session, start, check):
    """Reload every STEP seconds until check(value) holds or LOSS_WAIT passes; returns the seconds from start, or None."""
    while True:
        if check(rows(cdp, session)):
            return time.monotonic() - start
        if time.monotonic() - start >= LOSS_WAIT:
            return None
        load(cdp, session, lambda: cdp.call('Page.reload', {}, session))
        time.sleep(STEP)


def has_coffee(value):
    return value is not None and 'Coffee' in value


def round_(variant, exe, where):
    """One fresh browser: save through Page, then check the second tab. Returns a dict with the outcome."""
    root, url = where
    cls = NoTargetsCdp if variant == 'B' else NoFetchCdp if variant == 'D' else Cdp
    t_launch = time.monotonic()
    with browser.launch(exe, False) as (ws, _label):
        cdp = cls(ws, time.monotonic() + 120)
        try:
            if variant == 'C':
                time.sleep(1.5)
            page = Page(cdp, Path(root), url, False, None)
            err = page.start()
            held, reason = page.run({'do': 'fill', 'arg': '#name', 'extra': 'Coffee'})
            if err or not held:
                return {'variant': variant, 'outcome': 'error', 'text': err or reason}
            held, reason = page.run({'do': 'click', 'arg': '#save', 'extra': None})
            t_save = time.monotonic()
            if not held:
                return {'variant': variant, 'outcome': 'error', 'text': reason}
            s2, target2 = plain_open(cdp, url)
            first_read = has_coffee(rows(cdp, s2))
            delay = 0.0 if first_read else reload_until(cdp, s2, t_save, has_coffee)
            out = {'variant': variant, 'delay': delay, 'save_at': t_save - t_launch,
                   'outcome': 'ok' if first_read else 'late' if delay is not None else 'lost'}
            if out['outcome'] == 'lost':
                s3, target3 = plain_open(cdp, url)
                out['third'] = has_coffee(rows(cdp, s3))
                out['first_keeps'] = has_coffee(rows(cdp, page.current))
                evaluate(cdp, page.current, "localStorage.setItem('rows', JSON.stringify(['Tea']))")
                out['second_save'] = reload_until(cdp, s2, time.monotonic(), lambda v: v is not None and 'Tea' in v) is not None
                out['targets'] = (target2, target3)
            return out
        except CdpError as exc:
            return {'variant': variant, 'outcome': 'error', 'text': str(exc)}
        finally:
            cdp.close()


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
        (cls.root / 'save.html').write_text(PAGE, encoding='utf-8')
        cls.server = Server(('127.0.0.1', 0), functools.partial(Quiet, directory=str(cls.root)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def where(self, variant):
        if variant == 'E':
            return str(self.root), f'http://localhost:{self.server.server_address[1]}/save.html'
        return str(self.root), (self.root / 'save.html').as_uri()

    def test_measure_page_save_reaches_second_tab(self):
        started = time.monotonic()
        jobs = [v for _ in range(PER_VARIANT) for v in VARIANTS]  # interleaved: A B C D E A B ...

        def work(variant):
            if time.monotonic() - started > ROUNDS_TIME:
                return None  # the time limit: later rounds are not started
            return round_(variant, FOUND, self.where(variant))

        with concurrent.futures.ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            results = list(pool.map(work, jobs))
        done = [r for r in results if r]
        say(f'{len(done)} of {len(jobs)} rounds run in {time.monotonic() - started:.0f} s (limit {ROUNDS_TIME:.0f} s)')
        losses = 0
        for variant in VARIANTS:
            mine = [r for r in done if r['variant'] == variant]
            lost = [r for r in mine if r['outcome'] == 'lost']
            late = [r for r in mine if r['outcome'] == 'late']
            errors = [r for r in mine if r['outcome'] == 'error']
            longest = max((r['delay'] for r in late), default=None)
            say(f'variant {variant}: rounds {len(mine)}, lost {len(lost)}, late {len(late)}, errors {len(errors)}, '
                f'longest delay {"none" if longest is None else f"{longest:.2f} s"}')
            for r in lost:
                losses += 1
                if losses <= 3:
                    say(f'loss {losses} variant {variant}: save {r["save_at"]:.2f} s after browser start, '
                        f'third tab has key: {"yes" if r["third"] else "no"}, second save reaches second tab: '
                        f'{"yes" if r["second_save"] else "no"}, first tab keeps its key: {"yes" if r["first_keeps"] else "no"}, '
                        f'targets {json.dumps(r["targets"])}')
        for r in done:
            if r['outcome'] == 'error':
                say(f'error variant {r["variant"]}: {r.get("text", "")}')


if __name__ == '__main__':
    unittest.main()
