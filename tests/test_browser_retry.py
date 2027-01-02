"""The lost-save safety net: a file check whose new tab or reload keeps the old saved data is started again in a fresh browser.

Runs browser_check.run with a fake browser launch and a fake page (the saved-data model of test_browser_storage_reload); no browser."""
import contextlib, io, shutil, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from test_browser_storage_reload import SavedCdp  # noqa: E402

from engine import browser, browser_check  # noqa: E402

NOTE = 'note: the browser lost saved data, so the check was started again in a fresh browser'
TIMEOUT = 'note: the browser did not pass on the saved data'
STEPS = [{'do': 'click', 'arg': '#add', 'extra': None}, {'do': 'new_tab', 'arg': None, 'extra': None},
         {'do': 'see', 'arg': 'Tea', 'extra': None}]
LOST = {'stale': None, 'noisy': False}  # the new tab always starts with the old data
FRESH = {'stale': 1, 'noisy': False}  # the first load is old, the next one has the data
NOISY_LOST = {'stale': None, 'noisy': True}  # the given-up attempt also logs an error and asks for a blocked address


class RetryCdp(SavedCdp):
    """A SavedCdp that can also log an error and ask for a blocked address on every load, when noisy."""

    def __init__(self, plan):
        super().__init__(stale=plan['stale'])
        self.noisy = plan['noisy']

    def load(self, session):
        super().load(session)
        if self.noisy:
            self.on_event({'method': 'Runtime.consoleAPICalled', 'sessionId': session,
                           'params': {'type': 'error', 'args': [{'value': 'boom from the given-up attempt'}]}})
            self.on_event({'method': 'Fetch.requestPaused', 'sessionId': session,
                           'params': {'request': {'url': 'https://evil.example/x'}, 'requestId': 'r1'}})

    def send(self, method, params=None, session=None):
        pass

    def close(self):
        pass


DATA, EMPTY, OTHER = 'http://localhost 8:aaaa', 'http://localhost 0:1505', 'http://other.test 0:1505'
TAB_STEPS = [{'do': 'new_tab', 'arg': None, 'extra': None}, {'do': 'tab', 'arg': 1, 'extra': None}]


class TabsCdp:
    """Two tabs of one origin. The second tab starts with the same data; then its data differs for good ('lost'), differs
    for 1 s then agrees ('equal'), or is another origin's data ('origin')."""

    def __init__(self, mode):
        self.mode, self.values, self.start, self.ctx_value = mode, {'S1': DATA}, {}, {}
        self.tabs, self.loads, self.diverged_at = 1, 0, None
        self.on_event, self.deadline = None, time.monotonic() + 60

    def load(self, session):
        self.loads += 1
        value = self.values.get(session, DATA)
        self.start[session] = value
        ctx = 100 + self.loads
        self.ctx_value[ctx] = value
        self.on_event({'method': 'Runtime.executionContextCreated', 'sessionId': session,
                       'params': {'context': {'id': ctx, 'name': 'solis-start', 'auxData': {'frameId': 'F'}}}})
        if session == 'S2' and self.diverged_at is None:
            self.diverged_at = time.monotonic()
            self.values['S2'] = OTHER if self.mode == 'origin' else EMPTY

    def call(self, method, params=None, session=None, timeout=10.0):
        if method == 'Target.createTarget':
            return {'targetId': 'T2'}
        if method == 'Target.attachToTarget':
            self.tabs += 1
            self.values[f'S{self.tabs}'] = DATA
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
        if method == 'Runtime.callFunctionOn':
            op = params['arguments'][0]['value']
            if op == 'storage_dump':
                if session == 'S2' and self.mode == 'equal' and time.monotonic() - self.diverged_at >= 1.0:
                    self.values['S2'] = DATA  # the browser passed the data on after about 1 s
                return {'result': {'value': {'data': self.values.get(session, DATA)}}}
            return {'result': {'value': {'ok': True}}}
        return {}

    def wait(self, method, session=None, timeout=10.0):
        return {}

    def pump(self, seconds):
        time.sleep(seconds)

    def forget(self):
        pass

    def send(self, method, params=None, session=None):
        pass

    def close(self):
        pass


class Harness:
    """Counts the browsers opened and closed, and the profile folders made and removed."""

    def __init__(self, plan, make=None):
        self.plan, self.make, self.attempts, self.open_now, self.max_open, self.profiles = plan, make, 0, 0, 0, []

    def launch(self, exe, watch):
        return self.browser()

    @contextlib.contextmanager
    def browser(self):
        profile = Path(tempfile.mkdtemp(prefix='solis-browser-'))
        self.profiles.append(profile)
        self.open_now += 1
        self.max_open = max(self.max_open, self.open_now)
        try:
            yield 'ws://127.0.0.1:1/fake', 'Chrome 157'
        finally:
            self.open_now -= 1
            shutil.rmtree(profile, ignore_errors=True)

    def cdp(self, url, deadline):
        plan = self.plan[min(self.attempts, len(self.plan) - 1)]
        self.attempts += 1
        return self.make(plan) if self.make else RetryCdp(plan)

    def run(self, url, limit=None, steps=STEPS):
        out = io.StringIO()
        patches = [mock.patch.object(browser, 'find', return_value='C:/fake/chrome.exe'),
                   mock.patch.object(browser, 'launch', side_effect=self.launch),
                   mock.patch.object(browser_check, 'Cdp', side_effect=self.cdp)]
        if limit is not None:
            patches.append(mock.patch.object(browser_check, 'CHECK_LIMIT', limit))
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(out):
            for patch in patches:
                stack.enter_context(patch)
            root = Path(tempfile.mkdtemp(prefix='solis-retry-'))
            try:
                code = browser_check.run(url, steps, None, False, '', root, {})
            finally:
                shutil.rmtree(root, ignore_errors=True)
        if self.open_now != 0:
            raise AssertionError('a browser was left open')
        if self.max_open != 1:
            raise AssertionError('two browsers were open at once')
        if any(p.exists() for p in self.profiles):
            raise AssertionError('a profile folder was left behind')
        return code, out.getvalue().splitlines()


FILE = 'file:///project/app.html'
LOCAL = 'http://localhost/app.html'


def count(lines, text):
    return sum(1 for line in lines if text in line)


class LostSaveRetry(unittest.TestCase):
    def test_lost_in_first_attempt_only_exits_0_with_note_and_one_report(self):
        h = Harness([LOST, FRESH])
        code, lines = h.run(FILE)
        self.assertEqual(code, 0, lines)
        self.assertEqual(h.attempts, 2)
        self.assertEqual(count(lines, NOTE), 1, lines)
        self.assertEqual(count(lines, 'Checked in'), 1, lines)
        self.assertEqual(count(lines, '2 new_tab'), 1, lines)
        self.assertEqual(count(lines, '3 see "Tea"'), 1, lines)

    def test_lost_in_every_attempt_makes_three_attempts_and_the_steps_decide(self):
        h = Harness([LOST])
        code, lines = h.run(FILE)
        self.assertEqual(code, 1, lines)
        self.assertEqual(h.attempts, 3)
        self.assertEqual(count(lines, 'Checked in'), 1, lines)
        self.assertTrue(any(line.startswith('FAIL') and '3 see "Tea"' in line for line in lines), lines)

    def test_localhost_page_is_attempted_once_and_keeps_its_timeout_note(self):
        h = Harness([LOST])
        code, lines = h.run(LOCAL)
        self.assertEqual(code, 1, lines)
        self.assertEqual(h.attempts, 1)
        self.assertEqual(count(lines, NOTE), 0, lines)
        self.assertGreaterEqual(count(lines, TIMEOUT), 1, lines)

    def test_given_up_attempt_console_errors_and_blocked_hosts_are_not_reported(self):
        h = Harness([NOISY_LOST, FRESH])
        code, lines = h.run(FILE)
        self.assertEqual(code, 0, lines)
        self.assertEqual(count(lines, 'boom from the given-up attempt'), 0, lines)
        self.assertEqual(count(lines, 'evil.example'), 0, lines)
        self.assertIn('Console errors: none', lines)
        self.assertIn('Blocked requests: none', lines)

    def test_no_more_attempts_when_the_time_is_used_up(self):
        h = Harness([LOST])
        code, lines = h.run(FILE, limit=2.0)
        self.assertEqual(code, 1, lines)
        self.assertEqual(h.attempts, 1)


class TabSwitchLoss(unittest.TestCase):
    def run_tabs(self, mode, url, attempts):
        h = Harness([mode] * attempts, make=TabsCdp)
        code, lines = h.run(url, steps=TAB_STEPS)
        return h, code, lines

    def test_tab_switch_with_different_data_for_good_is_repeated_in_a_fresh_browser(self):
        h, code, lines = self.run_tabs('lost', FILE, 3)
        self.assertEqual(h.attempts, 3, lines)
        self.assertEqual(count(lines, NOTE), 1, lines)
        self.assertEqual(count(lines, 'Checked in'), 1, lines)

    def test_tab_data_that_agrees_after_1_second_is_not_repeated(self):
        h, code, lines = self.run_tabs('equal', FILE, 3)
        self.assertEqual(h.attempts, 1, lines)
        self.assertEqual(count(lines, NOTE), 0, lines)

    def test_tabs_of_different_origins_are_not_repeated(self):
        h, code, lines = self.run_tabs('origin', FILE, 3)
        self.assertEqual(h.attempts, 1, lines)
        self.assertEqual(count(lines, NOTE), 0, lines)

    def test_localhost_tab_loss_is_attempted_once_and_noted(self):
        h, code, lines = self.run_tabs('lost', LOCAL, 3)
        self.assertEqual(h.attempts, 1, lines)
        self.assertTrue(any(line.strip().startswith('note:') for line in lines), lines)
        self.assertEqual(count(lines, NOTE), 0, lines)


if __name__ == '__main__':
    unittest.main()
