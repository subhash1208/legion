"""`solis browser` addresses: tricky local-looking addresses are refused by check and open; normal ones come back rebuilt. No browser is started."""
import sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402

from engine import browser_cli  # noqa: E402

REFUSED = ['http://evil.test\\@localhost/', 'http://evil.test\\\\@localhost:5000/', 'http://user@localhost/',
           'http://localhost/\tx', 'http://localhost/\nx', 'http://localhost/ x', ' http://localhost/', 'http://[::1']
REBUILT = {'http://LOCALHOST': 'http://localhost/', 'http://[::1]:5000/x?y=1#z': 'http://[::1]:5000/x?y=1#z'}


class Addresses(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = {'DISPLAY': ':0', 'CLAUDE_PROJECT_DIR': str(self.root), 'SOLIS_HOME': str(self.root / 'solis')}

    def test_page_target_refuses_tricky_addresses(self):
        for text in REFUSED:
            with self.subTest(text=text):
                url, why = browser_cli.page_target(text, self.root)
                self.assertIsNone(url)
                self.assertTrue(why)

    def test_open_refuses_tricky_addresses_and_opens_nothing(self):
        for text in REFUSED:
            with self.subTest(text=text), \
                    mock.patch.object(browser_cli.webbrowser, 'open') as wb, \
                    mock.patch.object(browser_cli.os, 'startfile', create=True) as sf:
                self.assertEqual(browser_cli.open_page(text, self.root, self.env), 2)
                wb.assert_not_called()
                sf.assert_not_called()

    def test_normal_local_addresses_come_back_rebuilt(self):
        for text, want in REBUILT.items():
            with self.subTest(text=text):
                self.assertEqual(browser_cli.page_target(text, self.root)[0], want)


if __name__ == '__main__':
    unittest.main()
