"""A new tab or a reload after a click: the saved-data rule loads the page again with growing pauses for an old state, and
stops at once for a state the app wrote itself; no browser is started."""
import sys, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from engine.browser_page import Page  # noqa: E402
from engine.browser_storage import CHANGED, LATE, RELOADED, TIMEOUT, WAIT_SAVED  # noqa: E402

SPOT = {'x': 300, 'y': 200}
OLD, NEW = 'http://localhost 0:1505', 'http://localhost 8:bbbb'  # an empty store, then the saved data; origin first
OWN = 'http://localhost 9:cccc'  # a state the app wrote while the page was closing


class SavedCdp:
    """A page whose saved data becomes NEW on a click. After the click, loads up to `stale` start with OLD (None: always OLD);
    `own` makes every load start with the app's own new state; unknown=True: the start is never reported."""

    def __init__(self, stale=1, unknown=False, own=None):
        self.stale, self.unknown, self.own = stale, unknown, own
        self.clicked, self.presses, self.tabs, self.after = False, 0, 1, 0
        self.start, self.ctx_value = {'S1': OLD}, {}
        self.on_event, self.deadline = None, time.monotonic() + 60

    def load(self, session):
        if not self.clicked:
            value = OLD
        else:
            self.after += 1
            if self.own:
                value = self.own
            else:
                value = OLD if self.stale is None or self.after <= self.stale else NEW
        self.start[session] = value
        if self.unknown:
            return
        ctx = 100 + self.after
        self.ctx_value[ctx] = value
        self.on_event({'method': 'Runtime.executionContextCreated', 'sessionId': session,
                       'params': {'context': {'id': ctx, 'name': 'solis-start', 'auxData': {'frameId': 'F'}}}})

    def call(self, method, params=None, session=None, timeout=10.0):
        if method == 'Target.createTarget':
            return {'targetId': 'T2'}
        if method == 'Target.attachToTarget':
            self.tabs += 1
            return {'sessionId': f'S{self.tabs}'}
        if method in ('Page.navigate', 'Page.reload'):
            self.load(session)
            return {}
        if method == 'Page.getFrameTree':
            return {'frameTree': {'frame': {'id': 'F'}}}
        if method == 'Runtime.evaluate':
            if 'contextId' in params:
                return {'result': {'value': self.ctx_value[params['contextId']]}}
            return {'result': {'objectId': 'W'}}
        if method == 'Input.dispatchMouseEvent':
            if params['type'] == 'mousePressed':
                self.presses += 1
            if params['type'] == 'mouseReleased':
                self.clicked, self.after = True, 0
                self.start[session] = NEW  # the page shows the click at once
            return {}
        if method == 'Runtime.callFunctionOn':
            op = params['arguments'][0]['value']
            if op == 'locate':
                return {'result': {'value': SPOT}}
            if op == 'storage_dump':
                return {'result': {'value': {'data': NEW if self.clicked else OLD}}}
            if op == 'text':
                shown = 'Tea' if self.start.get(session) == NEW else 'none'
                return {'result': {'value': {'title': 'T', 'text': 'Items: ' + shown}}}
            return {'result': {'value': {'ok': True}}}
        return {}

    def wait(self, method, session=None, timeout=10.0):
        return {}  # the load event arrives at once

    def pump(self, seconds):
        time.sleep(seconds)  # the real pauses, so the growing ones are measured

    def forget(self):
        pass


def page_after_click(cdp):
    page = Page(cdp, Path('.'), 'http://localhost/', False, None)
    page.url, page.current = 'http://localhost/', 'S1'
    held, reason = page.do_click('#add', None)
    assert held, reason
    return page


class StaleThenFresh(unittest.TestCase):
    def test_new_tab_that_starts_empty_is_loaded_once_more_and_ends_on_new_data(self):
        cdp = SavedCdp(stale=1)
        page = page_after_click(cdp)
        self.assertEqual(page.do_new_tab(None, None), (True, ''))
        self.assertIn('Items: Tea', page.act('text')['text'])
        self.assertEqual((cdp.presses, cdp.after), (1, 2))
        notes = page.take_notes()
        self.assertTrue(any(note.startswith(LATE) and '(after ' in note for note in notes), notes)

    def test_reload_that_starts_empty_is_loaded_once_more_and_ends_on_new_data(self):
        cdp = SavedCdp(stale=1)
        page = page_after_click(cdp)
        self.assertEqual(page.do_reload(None, None), (True, ''))
        self.assertIn('Items: Tea', page.act('text')['text'])
        self.assertEqual((cdp.presses, cdp.after), (1, 2))
        notes = page.take_notes()
        self.assertTrue(any(note.startswith(RELOADED) and '(after ' in note for note in notes), notes)


class NeverFresh(unittest.TestCase):
    def check(self, step):
        cdp = SavedCdp(stale=None)
        page = page_after_click(cdp)
        start = time.monotonic()
        self.assertEqual(step(page), (True, ''))
        self.assertGreaterEqual(time.monotonic() - start, WAIT_SAVED - 1)  # the pauses grow until the limit
        self.assertLess(time.monotonic() - start, WAIT_SAVED + 5)
        self.assertGreater(cdp.after, 2)  # more than one extra load, with pauses between them
        self.assertEqual(cdp.presses, 1)
        self.assertTrue(any(note.startswith(TIMEOUT) for note in page.take_notes()))

    def test_new_tab_with_data_that_never_comes_grows_the_pauses_and_goes_on_at_the_limit(self):
        self.check(lambda page: page.do_new_tab(None, None))

    def test_reload_with_data_that_never_comes_grows_the_pauses_and_goes_on_at_the_limit(self):
        self.check(lambda page: page.do_reload(None, None))


class AppsOwnWrite(unittest.TestCase):
    def test_state_the_app_wrote_while_closing_is_loaded_once_and_noted(self):
        cdp = SavedCdp(own=OWN)
        page = page_after_click(cdp)
        self.assertEqual(page.do_reload(None, None), (True, ''))
        self.assertEqual(cdp.after, 1)
        self.assertTrue(any(note.startswith(CHANGED) for note in page.take_notes()))


class UnknownStart(unittest.TestCase):
    def test_unknown_start_record_makes_no_extra_load(self):
        cdp = SavedCdp(stale=1, unknown=True)
        page = page_after_click(cdp)
        self.assertEqual(page.do_new_tab(None, None), (True, ''))
        self.assertEqual(cdp.after, 1)


if __name__ == '__main__':
    unittest.main()
