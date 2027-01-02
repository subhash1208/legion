"""One browser session for a check: tabs, the steps' actions on the page, and their waits and checks."""
from __future__ import annotations
import base64, os, re, time
from pathlib import Path

from engine.browser_events import MAX_LINES, Events, safe  # MAX_LINES is re-exported for the report limits
from engine.browser_js import ACT_JS
from engine.browser_paths import inside, link_target
from engine.browser_storage import START_JS, WORLD, forget, fresh, settled
from engine.browser_ws import Cdp, CdpError, ConnectionLost

PRESS = {'Tab': (9, ''), 'Enter': (13, '\r'), 'Escape': (27, ''), 'Space': (32, ' '),
         'ArrowLeft': (37, ''), 'ArrowUp': (38, ''), 'ArrowRight': (39, ''), 'ArrowDown': (40, '')}
WAIT = 3.0  # seconds a step waits for an element or text to appear (or go away)
GONE = 0.3  # seconds a not_see step watches for the text to show up
PAGE_CHANGED = re.compile(r'Cannot find context|Execution context was destroyed')  # the page moved under a step; one more try


class Page(Events):
    """The tabs of one check. Every request and dialog is answered as it arrives, also while a step waits."""

    def __init__(self, cdp: Cdp, root: Path, url: str, watch: bool, shots: Path | None) -> None:
        self.cdp, self.root, self.url, self.watch, self.shots = cdp, root, url, watch, shots
        self.tabs: list[str] = []  # session ids of the tabs the check attached to
        self.targets: set[str] = set()  # their target ids; any other page the browser opens is refused
        self.current = ''
        self.size = (1280, 800)
        self.sizes: list[str] = []  # the sizes the check used, for the report
        self.console: list[str] = []
        self.blocked: list[str] = []
        self.notes: list[str] = []
        self.dialog_next = 'accept'
        self.sent = False  # True once a step has sent an action to the page; such a step is never repeated
        self.worlds: dict = {}  # (session, frame) -> the start-of-document world's context id, see browser_storage
        self.seen: set = set()  # saved-data states this check has seen: a page that starts with one of them is an old state
        self.check_deadline: float | None = None  # the whole check's limit; a new tab or reload may use the time up to it
        cdp.on_event = self._on_event

    def start(self) -> str | None:
        """Open the first tab on the page; returns the error text, or None."""
        self.cdp.call('Browser.setDownloadBehavior', {'behavior': 'deny'})  # nothing is saved to disk
        self.cdp.call('Target.setDiscoverTargets', {'discover': True})  # to see pages the site opens on its own
        targets = self.cdp.call('Target.getTargets').get('targetInfos', [])
        first = next((t['targetId'] for t in targets if t.get('type') == 'page'), None)
        self._attach(first or self.cdp.call('Target.createTarget', {'url': 'about:blank'})['targetId'])
        return self.navigate(self.url)

    def _attach(self, target: str) -> None:
        sess = self.cdp.call('Target.attachToTarget', {'targetId': target, 'flatten': True})['sessionId']
        self.tabs.append(sess)
        self.targets.add(target)
        self.current = sess
        for method, params in (('Page.enable', {}), ('Runtime.enable', {}), ('Log.enable', {}),
                               ('Fetch.enable', {'patterns': [{'urlPattern': '*'}]})):
            self.cdp.call(method, params, sess)
        self.cdp.call('Page.addScriptToEvaluateOnNewDocument', {'source': START_JS, 'worldName': WORLD}, sess)
        self._size(sess)

    def _size(self, sess: str) -> None:
        w, h = self.size
        self.cdp.call('Emulation.setDeviceMetricsOverride',
                      {'width': w, 'height': h, 'deviceScaleFactor': 1, 'mobile': w <= 600}, sess)
        if f'{w}x{h}' not in self.sizes:
            self.sizes.append(f'{w}x{h}')

    def set_size(self, w: int, h: int) -> None:
        self.size = (w, h)
        self._size(self.current)

    def navigate(self, url: str) -> str | None:
        self.cdp.forget()
        forget(self)
        res = self.cdp.call('Page.navigate', {'url': url}, self.current)
        return res.get('errorText') or self._loaded()

    def reload(self) -> str | None:
        self.cdp.forget()
        forget(self)
        self.cdp.call('Page.reload', {}, self.current)
        return self._loaded()

    def _loaded(self) -> str | None:
        return None if self.cdp.wait('Page.loadEventFired', self.current, timeout=10) is not None else 'the page did not finish loading'

    def act(self, op: str, arg: str | None = None, extra: str | None = None) -> dict:
        """Run the fixed page script; the arguments travel as JSON values, never as code."""
        win = self.cdp.call('Runtime.evaluate', {'expression': 'window'}, self.current).get('result', {}).get('objectId')
        if not win:
            return {'error': 'the page is not ready'}
        res = self.cdp.call('Runtime.callFunctionOn', {'objectId': win, 'functionDeclaration': ACT_JS, 'returnByValue': True,
                                                       'arguments': [{'value': op}, {'value': arg}, {'value': extra}]},
                            self.current)
        value = res.get('result', {}).get('value')
        return value if isinstance(value, dict) else {'error': 'the page script failed'}

    def take_notes(self) -> list[str]:
        notes, self.notes = self.notes, []
        return notes

    def run(self, step: dict) -> tuple[bool, str]:
        """Run one checked step; returns (held, reason). A step that hit a page change is tried once more, but only before it acted."""
        self.sent = False
        try:
            held = self._step(step)
        except CdpError as exc:
            if not PAGE_CHANGED.search(str(exc)) or self.sent:
                raise
            self.cdp.pump(0.3)
            self.sent = False
            held = self._step(step)
        self._remember()
        return held

    def _remember(self) -> None:
        """Record the saved data after a step, so a later page that starts with it counts as an old state."""
        try:
            data = self.act('storage_dump').get('data')
        except ConnectionLost:
            raise
        except CdpError:
            return  # the page is changing; the next step reads it again
        if data:
            self.seen.add(data)

    def _step(self, step: dict) -> tuple[bool, str]:
        return getattr(self, 'do_' + step['do'])(step['arg'], step['extra'])

    def do_fill(self, sel: str, value: str) -> tuple[bool, str]:
        return self._reason(self._edit('fill', sel, value), sel)

    def do_choose(self, sel: str, value: str) -> tuple[bool, str]:
        return self._reason(self._edit('choose', sel, value), sel)

    def do_click(self, sel: str, _: None) -> tuple[bool, str]:
        return self._reason(self._edit('click', sel), sel)

    def do_see(self, text: str, _: None) -> tuple[bool, str]:
        return self._see(text, True)

    def do_not_see(self, text: str, _: None) -> tuple[bool, str]:
        return self._see(text, False)

    def do_value(self, sel: str, expected: str) -> tuple[bool, str]:
        res = self.until(lambda: self.act('value', sel), lambda r: r.get('value') == expected)
        if 'value' not in res:
            return self._reason(res, sel)
        return (True, '') if res['value'] == expected else (False, f'page says its value is "{safe(res["value"])[:200]}"')

    def do_press(self, key: str, _: None) -> tuple[bool, str]:
        code, text = PRESS[key]
        down = {'type': 'keyDown', 'key': ' ' if key == 'Space' else key, 'code': key,
                'windowsVirtualKeyCode': code, 'nativeVirtualKeyCode': code}
        if text:
            down['text'] = text
        self.sent = True
        self.cdp.call('Input.dispatchKeyEvent', down, self.current)
        self.cdp.call('Input.dispatchKeyEvent', {**down, 'type': 'keyUp', 'text': ''}, self.current)
        return True, ''

    def do_reload(self, _: None, __: None) -> tuple[bool, str]:
        self.sent = True
        before = settled(self)
        err = fresh(self, before, self.reload(), 'reload')
        return (err is None), err or ''

    def do_size(self, wh: list, _: None) -> tuple[bool, str]:
        self.set_size(*wh)
        return True, ''

    def do_new_tab(self, _: None, __: None) -> tuple[bool, str]:
        self.sent = True
        before = settled(self)  # this tab's data, before the new one opens
        self._attach(self.cdp.call('Target.createTarget', {'url': 'about:blank'})['targetId'])
        err = fresh(self, before, self.navigate(self.url), 'tab')
        return (err is None), err or ''

    def do_tab(self, n: int, _: None) -> tuple[bool, str]:
        if n > len(self.tabs):
            return False, f'there are only {len(self.tabs)} tabs open'
        self.current = self.tabs[n - 1]
        self.cdp.call('Page.bringToFront', {}, self.current)  # the watched window shows the tab that was asked for
        return True, ''

    def do_dialog(self, choice: str, _: None) -> tuple[bool, str]:
        self.dialog_next = choice
        return True, ''

    def do_storage(self, key: str, value: str) -> tuple[bool, str]:
        self.sent = True
        return self._reason(self.act('storage', key, value), key)

    def do_shot(self, name: str, _: None) -> tuple[bool, str]:
        if self.shots is None:
            self._note(f'note: shot {name} was not saved, because no --shots folder was given')
            return True, ''
        target = self.shots / f'{name}.png'
        if link_target(target) is not None or not inside(target, self.shots):
            return False, f'the screenshot {name} would be a link or lead outside the --shots folder'
        data = self.cdp.call('Page.captureScreenshot', {'format': 'png'}, self.current)['data']
        try:
            target.unlink(missing_ok=True)  # a file of the same name from an earlier run; a link was refused above
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0))  # EXCL never follows a link
            with os.fdopen(fd, 'wb') as out:
                out.write(base64.b64decode(data))
        except OSError:
            return False, f'the screenshot {name} could not be saved'
        return True, ''

    def _edit(self, op: str, sel: str, extra: str | None = None) -> dict:
        """Find the element, then fill, choose or click it; while watched it is highlighted and found again before the action."""
        res = self._locate(sel)
        if 'x' not in res:
            return res
        if self.watch:
            self.act('mark', sel)
            self.cdp.pump(0.6)
        try:
            if self.watch:
                res = self._locate(sel)  # the page may have moved during the pause
                if 'x' not in res:
                    return res
            self.sent = True
            if op != 'click':
                try:
                    return self.act(op, sel, extra)
                except CdpError as exc:
                    if not PAGE_CHANGED.search(str(exc)):
                        raise
                    return {'ok': True}  # the change was sent and the page moved on: done, never sent again
            try:
                for kind in ('mousePressed', 'mouseReleased'):
                    self.cdp.call('Input.dispatchMouseEvent', {'type': kind, 'x': res['x'], 'y': res['y'],
                                                               'button': 'left', 'clickCount': 1}, self.current)
            except CdpError as exc:
                if not PAGE_CHANGED.search(str(exc)):
                    raise
                return {'ok': True}  # the press changed the page: the click held and is never sent again
            return {'ok': True}
        finally:
            if self.watch:
                try:
                    self.act('unmark', sel)
                except ConnectionLost:
                    raise
                except CdpError:
                    pass  # the click may have loaded a new page: the highlight went with the old one

    def _locate(self, sel: str) -> dict:
        """Where the element is once it is visible, not covered and at rest (two reads at one place); retried up to WAIT seconds."""
        end, last = time.monotonic() + WAIT, None
        while True:
            res = self.act('locate', sel)
            if 'x' in res:
                here = (res['x'], res['y'])
                if here == last:
                    return res
                last = here
            elif not (res.get('missing') or res.get('retry')):
                return res
            if time.monotonic() >= end:
                return res
            self.cdp.pump(0.05 if 'x' in res else 0.2)

    def until(self, call, done) -> dict:
        """Repeat a read until done(result) holds, up to WAIT seconds; the last result is returned."""
        end = time.monotonic() + WAIT
        while True:
            res = call()
            if done(res) or time.monotonic() >= end:
                return res
            self.cdp.pump(0.2)

    def _see(self, text: str, want: bool) -> tuple[bool, str]:
        """want: the text shows up within WAIT seconds; not want: it does not show for GONE seconds."""
        needle = ' '.join(text.split()).casefold()
        start, gone_since = time.monotonic(), None  # gone_since: when the text was last seen absent, for a not_see step
        while True:
            res = self.act('text')
            if 'text' not in res:
                return False, 'the page could not be read'
            shown = ' '.join(res['text'].split())
            found = needle in shown.casefold()
            now = time.monotonic()
            if found and want:
                return True, ''  # a see step is done at once
            if not want:
                if found:
                    gone_since = None  # the text is back: the absence has to start again
                else:
                    gone_since = now if gone_since is None else gone_since
                    if now - gone_since >= GONE:
                        return True, ''  # absent for GONE seconds in a row
            if now - start >= WAIT:
                break
            self.cdp.pump(0.1)
        if want:
            return False, f'not on the page; page says: {safe(shown[:300])}'
        return False, 'still on the page'

    @staticmethod
    def _reason(res: dict, sel: str) -> tuple[bool, str]:
        if res.get('ok'):
            return True, ''
        if res.get('missing'):
            return False, f'no element matches "{sel}"'
        return False, res.get('error') or res.get('retry') or 'the page did not answer'
