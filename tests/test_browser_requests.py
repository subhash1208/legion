"""Page requests during a check: only this computer's addresses and files inside the project go out; the rest is failed and listed."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402

from engine.browser_page import MAX_LINES, Page  # noqa: E402


class Stub:
    """A command sink that records what the page sends."""

    def __init__(self):
        self.sent, self.on_event = [], None

    def send(self, method, params=None, session=None):
        self.sent.append((method, params or {}, session))


class PageRequests(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'project'
        self.root.mkdir()
        self.cdp = Stub()
        self.page = Page(self.cdp, self.root, 'http://localhost/', False, None)

    def request(self, url, rid='r1'):
        """The decision the page makes for one request: the command it sent back."""
        self.cdp.sent.clear()
        self.page._on_event({'method': 'Fetch.requestPaused', 'params': {'request': {'url': url}, 'requestId': rid}, 'sessionId': 's'})
        return self.cdp.sent[0][0]

    def test_local_addresses_and_project_files_are_continued(self):
        for url in ('http://localhost:8080/app.js', 'http://127.0.0.1/x.css', 'http://[::1]:5000/', 'data:image/png;base64,AAA',
                    (self.root / 'index.html').as_uri()):
            with self.subTest(url=url):
                self.assertEqual(self.request(url), 'Fetch.continueRequest')
        self.assertEqual(self.page.blocked, [])

    def test_other_hosts_and_files_are_failed_and_listed(self):
        outside = (Path(self.tmp.name) / 'secret.txt').as_uri()
        for url in ('https://example.com/lib.js', 'http://localhost.evil.com/x', 'http://localhost@evil.test/x',
                    'file://evil-host/share/x.html', outside, 'ftp://localhost/x', ''):
            with self.subTest(url=url):
                self.assertEqual(self.request(url), 'Fetch.failRequest')
        self.assertEqual(self.page.blocked, ['example.com', 'localhost.evil.com', 'localhost@evil.test', 'evil-host',
                                             'file', 'localhost', 'unknown'])

    def test_blocked_hosts_are_listed_once_and_capped(self):
        for n in range(30):
            self.request(f'https://host{n}.example/x')
            self.request(f'https://host{n}.example/y')
        self.assertEqual(len(self.page.blocked), MAX_LINES)
        self.assertEqual(len(set(self.page.blocked)), MAX_LINES)

    def test_console_errors_are_recorded_once_and_cut_short(self):
        error = {'method': 'Runtime.consoleAPICalled', 'params': {'type': 'error', 'args': [{'value': 'boom'}]}}
        self.page._on_event(error)
        self.page._on_event(error)
        self.page._on_event({'method': 'Log.entryAdded', 'params': {'entry': {'level': 'error', 'source': 'console-api', 'text': 'no'}}})
        self.page._on_event({'method': 'Log.entryAdded', 'params': {'entry': {'level': 'error', 'source': 'network', 'text': 'net fail'}}})
        self.assertEqual(self.page.console, ['boom', 'net fail'])


if __name__ == '__main__':
    unittest.main()
