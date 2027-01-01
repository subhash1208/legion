"""Browser check recovery without a browser: unreadable pages, lost connections, page changes during a step, watched clicks."""
import contextlib, io, json, socket, sys, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from fake_devtools import FakeBrowser, handshake, read_frame, reply  # noqa: E402

from engine import browser, browser_check  # noqa: E402
from engine.browser_page import Page  # noqa: E402
from engine.browser_ws import CdpError, ConnectionLost, Socket  # noqa: E402

PAGE_CHANGED = 'Cannot find context with specified id'
ERROR = 'the page script failed'


class FakePage:
    """The part of a Page that the audit uses; `text` and `audit` answers are set per test."""

    def __init__(self, text, audit):
        self.answers = {'text': text, 'audit': audit}
        self.cdp = type('NoCdp', (), {'pump': staticmethod(lambda seconds: None)})()

    def act(self, op, *args):
        return self.answers[op]

    def set_size(self, w, h):
        pass

    def reload(self):
        return None


def quiet_audit(page):
    """Run _audit with no sleeps and no content wait; returns (held, printed lines)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), mock.patch.object(browser_check, 'CONTENT_WAIT', 0.0), \
            mock.patch.object(browser_check.time, 'sleep'):
        held = browser_check._audit(browser_check.Report(), page)
    return held, out.getvalue().splitlines()


class UnreadablePage(unittest.TestCase):
    def test_audit_that_cannot_be_read_fails_and_prints_no_360_px_ok(self):
        held, lines = quiet_audit(FakePage({'title': 'T', 'text': 'hello'}, {'error': ERROR}))
        self.assertFalse(held)
        self.assertTrue(any(line.startswith('FAIL') and 'could not be read' in line for line in lines), lines)
        self.assertFalse(any(line.startswith('ok') and '360 px' in line for line in lines), lines)

    def test_unreadable_text_is_not_called_blank(self):
        held, lines = quiet_audit(FakePage({'error': ERROR}, {'error': ERROR}))
        self.assertFalse(held)
        self.assertFalse(any('page is blank' in line for line in lines), lines)
        self.assertTrue(any('could not be read' in line for line in lines), lines)


class LostConnection(unittest.TestCase):
    def test_send_timeout_is_connection_lost(self):
        s = Socket.__new__(Socket)
        s.sock = mock.Mock(sendall=mock.Mock(side_effect=socket.timeout('timed out')))
        with self.assertRaises(ConnectionLost):
            s._send(0x1, b'{}')

    def test_read_oserror_is_connection_lost(self):
        s = Socket.__new__(Socket)
        s.buf = bytearray()
        s.sock = mock.Mock(recv=mock.Mock(side_effect=OSError('reset')))
        with self.assertRaises(ConnectionLost):
            s._fill()


def answer_all(conn, received):
    """A fake browser that answers every command with a canned result until the client closes."""
    answers = {'Target.getTargets': {'targetInfos': [{'type': 'page', 'targetId': 'T'}]},
               'Target.attachToTarget': {'sessionId': 'S'}, 'Page.navigate': {'frameId': 'F'},
               'Runtime.evaluate': {'result': {'objectId': 'W'}}}
    handshake(conn)
    while True:
        msg = json.loads(read_frame(conn)[3])
        conn.sendall(reply({'id': msg['id'], 'result': answers.get(msg['method'], {})}))
        if msg['method'] == 'Page.navigate':
            conn.sendall(reply({'method': 'Page.loadEventFired', 'params': {}, 'sessionId': 'S'}))


@contextlib.contextmanager
def fake_session(url):
    yield url, 'Chrome 157'


class LostConnectionThroughRun(unittest.TestCase):
    def test_send_timeout_mid_step_is_one_plain_line_and_exit_1(self):
        real_send = Socket._send

        def time_out_on_click(self, op, payload):
            if b'Runtime.callFunctionOn' in payload:  # the next frame the page step sends fails to go out
                self.sock.close()
                self.sock = mock.Mock(sendall=mock.Mock(side_effect=socket.timeout('timed out')))
            return real_send(self, op, payload)

        steps = [{'do': 'click', 'arg': '#x', 'extra': None}]
        out = io.StringIO()
        with FakeBrowser(answer_all) as fake, contextlib.redirect_stdout(out), \
                mock.patch.object(Socket, '_send', time_out_on_click), \
                mock.patch.object(browser, 'find', return_value='C:/fake/chrome.exe'), \
                mock.patch.object(browser, 'launch', side_effect=lambda exe, watch: fake_session(fake.url)):
            code = browser_check.run('http://localhost/x', steps, None, False, '', Path('.'), {})
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 1)
        self.assertNotIn('Traceback', out.getvalue())
        self.assertEqual(lines[1:], [browser_check.CLOSED], lines)


class FakeCdp:
    """Answers the page's commands: locate reads come from a list of positions; mouse events are recorded."""

    def __init__(self, positions):
        self.positions, self.mouse, self.on_event, self.deadline = list(positions), [], None, time.monotonic() + 60

    def call(self, method, params=None, session=None, timeout=10.0):
        if method == 'Runtime.evaluate':
            return {'result': {'objectId': 'W'}}
        if method == 'Input.dispatchMouseEvent':
            self.mouse.append(params)
            return {}
        if method == 'Runtime.callFunctionOn':
            op = params['arguments'][0]['value']
            if op == 'locate':
                value = self.positions.pop(0) if len(self.positions) > 1 else self.positions[0]
                return {'result': {'value': value}}
            return {'result': {'value': {'ok': True}}}
        return {}

    def pump(self, seconds):
        pass

    def forget(self):
        pass


class PageChanges(unittest.TestCase):
    def page(self, cdp):
        return Page(cdp, Path('.'), 'http://localhost/', False, None)

    def test_first_page_change_error_is_tried_once_more_and_holds(self):
        page = self.page(FakeCdp([]))
        with mock.patch.object(page, '_step', side_effect=[CdpError(PAGE_CHANGED), (True, '')]) as step:
            self.assertEqual(page.run({'do': 'see', 'arg': 'x', 'extra': None}), (True, ''))
        self.assertEqual(step.call_count, 2)

    def test_second_page_change_error_ends_the_step_as_a_failure(self):
        page = self.page(FakeCdp([]))
        steps = [{'do': 'see', 'arg': 'x', 'extra': None}]
        out = io.StringIO()
        with mock.patch.object(page, '_step', side_effect=[CdpError(PAGE_CHANGED), CdpError(PAGE_CHANGED), (True, '')]) as step, \
                contextlib.redirect_stdout(out):
            held = browser_check._steps(browser_check.Report(), page, steps, time.monotonic() + 60, False)
        self.assertFalse(held)
        self.assertEqual(step.call_count, 2)
        self.assertTrue(any(line.startswith('FAIL 1') for line in out.getvalue().splitlines()), out.getvalue())


class WatchedClick(unittest.TestCase):
    def test_watched_click_uses_the_position_read_after_the_pause(self):
        before, after = {'x': 100, 'y': 100}, {'x': 300, 'y': 200}
        cdp = FakeCdp([before, before, after, after])
        page = Page(cdp, Path('.'), 'http://localhost/', True, None)
        self.assertEqual(page.do_click('#go', None), (True, ''))
        self.assertTrue(cdp.mouse, 'no click was sent')
        for event in cdp.mouse:
            self.assertEqual((event['x'], event['y']), (300, 200))


if __name__ == '__main__':
    unittest.main()
