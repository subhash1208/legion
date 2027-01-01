"""Page changes during a fill and during the phone audit, and a page that stays unreadable; no browser is started."""
import contextlib, io, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from test_browser_recover import FakeCdp  # noqa: E402

from engine import browser_check  # noqa: E402
from engine.browser_page import Page  # noqa: E402
from engine.browser_ws import CdpError  # noqa: E402

DESTROYED = 'Execution context was destroyed, most likely because of a navigation.'
SPOT = {'x': 300, 'y': 200}


class OnceAfterSend(FakeCdp):
    """A FakeCdp whose page script call for `armed` is sent, then fails once with a page-change error."""

    def __init__(self, armed):
        super().__init__([SPOT] * 4)
        self.armed, self.ops = armed, []

    def call(self, method, params=None, session=None, timeout=10.0):
        if method != 'Runtime.callFunctionOn':
            return super().call(method, params, session, timeout)
        op = params['arguments'][0]['value']
        self.ops.append(op)
        result = super().call(method, params, session, timeout)
        if op == self.armed:
            self.armed = None
            raise CdpError(DESTROYED)
        return result


class FillAcrossPageChange(unittest.TestCase):
    def test_fill_that_errors_after_it_was_sent_holds_and_is_not_repeated(self):
        cdp = OnceAfterSend('fill')
        page = Page(cdp, Path('.'), 'http://localhost/', False, None)
        held, reason = page.run({'do': 'fill', 'arg': '#n', 'extra': 'Ada'})
        self.assertTrue(held, reason)
        self.assertEqual(cdp.ops.count('fill'), 1)


class AuditScript:
    """A page whose audit reads come from a list: an exception is raised, a dict is returned."""

    def __init__(self, audits):
        self.audits = list(audits)

    def pump(self, seconds):
        pass

    def act(self, op, *args):
        if op == 'text':
            return {'title': 'T', 'text': 'hello'}
        item = self.audits.pop(0) if len(self.audits) > 1 else self.audits[0]
        if isinstance(item, Exception):
            raise item
        return item

    def set_size(self, w, h):
        pass

    def reload(self):
        return None


def audit(audits):
    """Run the phone audit with no waits; returns (held, printed lines)."""
    page = AuditScript(audits)
    page.cdp = page
    out = io.StringIO()
    with contextlib.redirect_stdout(out), mock.patch.object(browser_check, 'CONTENT_WAIT', 0.0), \
            mock.patch.object(browser_check, 'AUDIT_SETTLE', 0.0), mock.patch.object(browser_check.time, 'sleep'):
        held = browser_check._audit(browser_check.Report(), page)
    return held, out.getvalue().splitlines()


class AuditAcrossPageChange(unittest.TestCase):
    def test_page_change_during_phone_audit_is_read_again_and_passes(self):
        held, lines = audit([CdpError(DESTROYED), {'sideways': False, 'cut': [], 'width': 360}])
        self.assertTrue(held, lines)
        self.assertIn('ok   360 px: no sideways scroll', lines)

    def test_audit_that_stays_unreadable_fails_with_could_not_be_read(self):
        held, lines = audit([CdpError(DESTROYED)])
        self.assertFalse(held)
        self.assertTrue(any(line.startswith('FAIL') and 'could not be read' in line for line in lines), lines)


if __name__ == '__main__':
    unittest.main()
