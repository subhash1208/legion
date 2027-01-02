"""What the page does during a check: its requests (only this computer and the project's files), console errors, popups and dialogs."""
from __future__ import annotations
import re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from engine.browser_paths import inside
from engine.browser_storage import WORLD

LOCAL_HOSTS = ('localhost', '127.0.0.1', '::1')
MAX_LINES = 20
CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069\u200e\u200f]')  # line breaks and text direction
HARMLESS = ('ERR_BLOCKED_BY_CLIENT', 'ERR_PROXY_CONNECTION_FAILED', 'ERR_NAME_NOT_RESOLVED')  # failures the check caused on purpose


def safe(text: object) -> str:
    """Text from the page or the steps with control characters replaced, so it cannot rewrite the report."""
    return CONTROL.sub(' ', str(text))


def allowed(url: str, root: Path) -> bool:
    """True for the requests a check may make: this computer's own addresses, and files inside the project."""
    parts = urlsplit(url)
    if parts.scheme in ('data', 'blob'):
        return True
    if parts.scheme == 'file':
        return parts.netloc in ('', 'localhost') and inside(url2pathname(parts.path), root)
    if parts.scheme in ('http', 'https', 'ws', 'wss'):
        return parts.hostname in LOCAL_HOSTS
    return False


class Events:
    """Event handling for a Page. Uses its cdp, root, targets, notes, console, blocked and dialog_next attributes."""

    def _note(self, text: str) -> None:
        if len(self.notes) < MAX_LINES:  # a page that alerts in a loop must not flood the report
            self.notes.append(text)

    def _blocked(self, url: str) -> None:
        parts = urlsplit(url)
        host = safe(parts.netloc or parts.scheme or 'unknown')[:200]
        if host not in self.blocked and len(self.blocked) < MAX_LINES:
            self.blocked.append(host)

    def _console(self, text: str, url: str = '') -> None:
        name = urlsplit(url).path.rsplit('/', 1)[-1] if url else ''  # a failed load names its file
        line = safe(' '.join(text.split()))[:300] + (f' [{safe(name)[:80]}]' if name else '')
        if line not in self.console and len(self.console) < MAX_LINES:
            self.console.append(line)

    @staticmethod
    def _harmless(entry: dict) -> bool:
        """A failed load the check caused on purpose, or a favicon: these never count as page errors."""
        if urlsplit(entry.get('url', '')).path == '/favicon.ico':
            return True
        text = entry.get('text', '')
        return any(code in text for code in HARMLESS) and urlsplit(entry.get('url', '')).hostname not in LOCAL_HOSTS

    def _popup(self, info: dict) -> None:
        """Close a page the site opened on its own (window.open, target=_blank): it is not attached, so it is refused."""
        url = info.get('url', '')
        if info.get('type') != 'page' or info.get('targetId') in self.targets:
            return
        if url in ('', 'about:blank') and not info.get('openerId'):  # a blank tab of our own, created just now
            return
        self.cdp.send('Target.closeTarget', {'targetId': info.get('targetId', '')})
        where = safe(urlsplit(url).netloc or url or 'a blank page')
        self._note(f'note: a window the page opened to {where} was closed; its own errors are not counted')

    def _on_event(self, msg: dict) -> None:
        method, params, sess = msg['method'], msg.get('params') or {}, msg.get('sessionId')
        if method == 'Fetch.requestPaused':
            url, rid = params['request']['url'], params['requestId']
            if allowed(url, self.root):
                self.cdp.send('Fetch.continueRequest', {'requestId': rid}, sess)
            else:
                self._blocked(url)
                self.cdp.send('Fetch.failRequest', {'requestId': rid, 'errorReason': 'BlockedByClient'}, sess)
        elif method == 'Runtime.executionContextCreated' and params.get('context', {}).get('name') == WORLD:
            aux = params['context'].get('auxData', {})  # the start-of-document world of one frame; a reload replaces it
            self.worlds[(sess, aux.get('frameId'))] = params['context']['id']
        elif method == 'Target.targetCreated':
            self._popup(params.get('targetInfo', {}))
        elif method == 'Runtime.consoleAPICalled' and params.get('type') == 'error':
            self._console(' '.join(str(a.get('value', a.get('description', ''))) for a in params.get('args', [])))
        elif method == 'Runtime.exceptionThrown':
            det = params.get('exceptionDetails', {})
            self._console(det.get('exception', {}).get('description') or det.get('text', 'uncaught error'))
        elif method == 'Log.entryAdded' and params.get('entry', {}).get('level') == 'error':
            entry = params['entry']
            if entry.get('source') not in ('console-api', 'javascript') and not self._harmless(entry):  # those two come as Runtime events
                self._console(entry.get('text', ''), entry.get('url', ''))
        elif method == 'Page.javascriptDialogOpening':
            choice, self.dialog_next = self.dialog_next, 'accept'
            self.cdp.send('Page.handleJavaScriptDialog', {'accept': choice == 'accept'}, sess)
            self._note(f'note: page says "{safe(params.get("message", "")[:80])}" in a {safe(params.get("type", "dialog"))} '
                       f'dialog; it was {"accepted" if choice == "accept" else "dismissed"}')
