"""Watched clicks that hit a page change after the click, and a profile folder that cannot be made; no browser is started."""
import contextlib, io, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from test_browser_recover import FakeCdp  # noqa: E402

from engine import browser, browser_check  # noqa: E402
from engine.browser_page import Page  # noqa: E402
from engine.browser_ws import CdpError  # noqa: E402

PAGE_CHANGED = 'Cannot find context with specified id'
SPOT = {'x': 300, 'y': 200}


class FlakyCdp(FakeCdp):
    """A FakeCdp whose next command matching `armed` (an unmark op or a mouse event type) fails once with a page-change error."""

    def __init__(self, armed):
        super().__init__([SPOT] * 4)
        self.armed = armed

    def call(self, method, params=None, session=None, timeout=10.0):
        key = None
        if method == 'Runtime.callFunctionOn':
            key = params['arguments'][0]['value']
        elif method == 'Input.dispatchMouseEvent':
            key = params['type']
        if key is not None and key == self.armed:
            self.armed = None
            raise CdpError(PAGE_CHANGED)
        return super().call(method, params, session, timeout)


class WatchedClickErrors(unittest.TestCase):
    def click(self, armed):
        cdp = FlakyCdp(armed)
        page = Page(cdp, Path('.'), 'http://localhost/', True, None)
        return page.run({'do': 'click', 'arg': '#go', 'extra': None}), cdp

    def test_unmark_page_change_after_click_holds_and_clicks_once(self):
        (held, reason), cdp = self.click('unmark')
        self.assertTrue(held, reason)
        self.assertEqual([e['type'] for e in cdp.mouse].count('mousePressed'), 1)

    def test_page_change_after_mouse_press_holds_and_clicks_once(self):
        (held, reason), cdp = self.click('mouseReleased')
        self.assertTrue(held, reason)
        self.assertEqual([e['type'] for e in cdp.mouse].count('mousePressed'), 1)


class ProfileFolderFull(unittest.TestCase):
    def test_full_disk_when_profile_is_made_is_one_plain_line_and_exit_3(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                mock.patch.object(browser, 'find', return_value='C:/fake/chrome.exe'), \
                mock.patch.object(browser.tempfile, 'mkdtemp', side_effect=OSError(28, 'No space left on device')):
            code = browser_check.run('http://localhost/x', None, None, False, '', Path('.'), {})
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 3)
        self.assertEqual(len(lines), 2, lines)  # the mode line, then the one plain line
        self.assertNotIn('window was closed', lines[1])
        self.assertNotIn('Traceback', out.getvalue())


if __name__ == '__main__':
    unittest.main()
