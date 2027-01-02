"""A reload whose document starts with the page's opening saved data counts as an old state, so a lost save is not taken for
the app's own write. Goes through Page.run; no browser is started."""
import sys, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from engine.browser_page import Page  # noqa: E402
from engine.browser_storage import CHANGED, TIMEOUT, WAIT_SAVED, SaveLost  # noqa: E402

SPOT = {'x': 300, 'y': 200}
EMPTY = 'http://localhost 0:1505'  # an empty store
OPENED = 'http://localhost 12:aaaa'  # the data the page cleared to on its first load (state A)
SAVED = 'http://localhost 20:bbbb'  # the data after the click (state B)
UNSEEN = 'http://localhost 7:cccc'  # data no step has shown before
CLICK = {'do': 'click', 'arg': '#add', 'extra': None}
RELOAD = {'do': 'reload', 'arg': None, 'extra': None}
SEE = {'do': 'see', 'arg': 'Tea', 'extra': None}


class LossCdp:
    """A page whose saved data goes through `states`, one value per click. Each reload starts with the next of `starts` (the
    last repeats) and the saved data becomes what that document started with."""

    def __init__(self, states, starts):
        self.states, self.starts = states, starts
        self.clicks, self.reloads, self.store = 0, 0, states[0]
        self.ctx, self.ctx_value, self.on_event, self.deadline = 100, {}, None, time.monotonic() + 60

    def call(self, method, params=None, session=None, timeout=10.0):
        if method == 'Page.reload':
            self.reloads += 1
            start = self.starts[min(self.reloads - 1, len(self.starts) - 1)]
            self.store, self.ctx = start, self.ctx + 1
            self.ctx_value[self.ctx] = start
            self.on_event({'method': 'Runtime.executionContextCreated', 'sessionId': session,
                           'params': {'context': {'id': self.ctx, 'name': 'solis-start', 'auxData': {'frameId': 'F'}}}})
            return {}
        if method == 'Page.getFrameTree':
            return {'frameTree': {'frame': {'id': 'F'}}}
        if method == 'Runtime.evaluate':
            if 'contextId' in params:
                return {'result': {'value': self.ctx_value[params['contextId']]}}
            return {'result': {'objectId': 'W'}}
        if method == 'Input.dispatchMouseEvent':
            if params['type'] == 'mouseReleased':
                self.clicks += 1
                self.store = self.states[min(self.clicks, len(self.states) - 1)]
            return {}
        if method == 'Runtime.callFunctionOn':
            op = params['arguments'][0]['value']
            if op == 'locate':
                return {'result': {'value': SPOT}}
            if op == 'storage_dump':
                return {'result': {'value': {'data': self.store}}}
            if op == 'text':
                shown = 'Tea' if self.store == self.states[-1] else 'none'
                return {'result': {'value': {'title': 'T', 'text': 'Items: ' + shown}}}
            return {'result': {'value': {'ok': True}}}
        return {}

    def wait(self, method, session=None, timeout=10.0):
        return {}  # the load event arrives at once

    def pump(self, seconds):
        time.sleep(seconds)  # the real pauses, so the growing ones are measured

    def forget(self):
        pass


def page_for(states, starts, may_retry):
    cdp = LossCdp(states, starts)
    page = Page(cdp, Path('.'), 'http://localhost/', False, None)
    page.url, page.current = 'http://localhost/', 'S1'
    page.may_retry = lambda: may_retry
    return cdp, page


class OpeningStateLost(unittest.TestCase):
    def test_reload_that_starts_with_opening_state_raises_save_lost_when_retry_is_allowed(self):
        cdp, page = page_for([OPENED, SAVED], [OPENED], may_retry=True)
        self.assertEqual(page.run(CLICK), (True, ''))
        with self.assertRaises(SaveLost):
            page.run(RELOAD)
        self.assertGreater(cdp.reloads, 1)
        self.assertFalse(any(note.startswith(CHANGED) for note in page.take_notes()))

    def test_reload_that_starts_with_opening_state_prints_timeout_on_last_attempt(self):
        cdp, page = page_for([OPENED, SAVED], [OPENED], may_retry=False)
        self.assertEqual(page.run(CLICK), (True, ''))
        start = time.monotonic()
        self.assertEqual(page.run(RELOAD), (True, ''))
        notes = page.take_notes()
        self.assertTrue(any(note.startswith(TIMEOUT) for note in notes), notes)
        self.assertFalse(any(note.startswith(CHANGED) for note in notes), notes)
        self.assertGreater(cdp.reloads, 1)
        self.assertGreaterEqual(time.monotonic() - start, WAIT_SAVED - 1)


class EarlierStateLost(unittest.TestCase):
    """The state A was made by a click before the save; the reload starts with it again."""

    def test_reload_that_starts_with_state_from_earlier_step_raises_save_lost_when_retry_is_allowed(self):
        cdp, page = page_for([EMPTY, OPENED, SAVED], [OPENED], may_retry=True)
        self.assertEqual(page.run(CLICK), (True, ''))
        self.assertEqual(page.run(CLICK), (True, ''))
        with self.assertRaises(SaveLost):
            page.run(RELOAD)
        self.assertFalse(any(note.startswith(CHANGED) for note in page.take_notes()))

    def test_reload_that_starts_with_state_from_earlier_step_prints_timeout_on_last_attempt(self):
        cdp, page = page_for([EMPTY, OPENED, SAVED], [OPENED], may_retry=False)
        self.assertEqual(page.run(CLICK), (True, ''))
        self.assertEqual(page.run(CLICK), (True, ''))
        self.assertEqual(page.run(RELOAD), (True, ''))
        notes = page.take_notes()
        self.assertTrue(any(note.startswith(TIMEOUT) for note in notes), notes)
        self.assertFalse(any(note.startswith(CHANGED) for note in notes), notes)


class UnseenStateIsOwnWrite(unittest.TestCase):
    def test_reload_that_starts_with_unseen_state_is_loaded_once_and_noted_changed(self):
        cdp, page = page_for([OPENED, SAVED], [UNSEEN], may_retry=True)
        self.assertEqual(page.run(CLICK), (True, ''))
        self.assertEqual(page.run(RELOAD), (True, ''))
        self.assertEqual(cdp.reloads, 1)
        self.assertTrue(any(note.startswith(CHANGED) for note in page.take_notes()))


class DeletedDataStillFails(unittest.TestCase):
    def test_app_that_deletes_its_data_raises_save_lost_when_retry_is_allowed(self):
        cdp, page = page_for([OPENED, SAVED], [EMPTY], may_retry=True)
        self.assertEqual(page.run(CLICK), (True, ''))
        with self.assertRaises(SaveLost):
            page.run(RELOAD)

    def test_app_that_deletes_its_data_fails_its_see_step_on_last_attempt(self):
        cdp, page = page_for([OPENED, SAVED], [EMPTY], may_retry=False)
        self.assertEqual(page.run(CLICK), (True, ''))
        self.assertEqual(page.run(RELOAD), (True, ''))
        self.assertTrue(any(note.startswith(TIMEOUT) for note in page.take_notes()))
        held, reason = page.run(SEE)
        self.assertFalse(held, reason)


if __name__ == '__main__':
    unittest.main()
