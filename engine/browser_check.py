"""`solis browser check` run: the default audit or a steps file in one browser, then the report and the exit code.
A steps file on a project page whose saved data never arrived is run again in a fresh browser (the last attempt's report is printed)."""
from __future__ import annotations
import json, time
from pathlib import Path

from engine import browser
from engine.browser_page import PAGE_CHANGED, Page, safe
from engine.browser_storage import SaveLost
from engine.browser_ws import Cdp, CdpError, ConnectionLost

CHECK_LIMIT, WATCH_LIMIT, STEP_LIMIT, PACE = 60, 180, 10, 0.6  # seconds; PACE is the pause between watched steps
RETRY_MIN, ATTEMPTS = 30, 3  # a new attempt needs RETRY_MIN seconds left; all attempts together get 2.5 hidden checks (150 s)
OUT_LIMIT, LINE_LIMIT, TITLE_LIMIT = 20_000, 400, 200  # characters of report in all, in one line, and of the page title
CLOSED = 'the browser window was closed'
LOST = 'note: the browser lost saved data, so the check was started again in a fresh browser'
CONTENT_WAIT = 3.0  # seconds the audit waits for a blank page to draw something
AUDIT_SETTLE = 1.5  # seconds the 360 px audit keeps reading the layout; a problem still there at the end fails
NO_BROWSER = ('No Chrome, Edge or Chromium was found on this computer. Install Chrome or Edge, or set SOLIS_BROWSER '
              'to the program file of a browser.')
NO_VIEWPORT = '360 px: the page is not set up for phones (its viewport line is missing or has a fixed width)'
MODE = {True: 'Testing in a window you can watch. Please do not click in it until it closes.',
        False: 'Testing in a hidden browser, so you will not see a window.'}
TAIL = {True: 'window', False: 'hidden window'}
SETTLE = {True: 2.0, False: 0.5}  # seconds after the steps for late errors to arrive; watched runs keep the last page longer


class Report:
    """Report lines up to OUT_LIMIT characters, then says the rest was left out. Printed at once, or kept for flush() when collecting."""

    def __init__(self, collect: bool = False) -> None:
        self.collect, self.lines = collect, []
        self.used, self.full = 0, False

    def line(self, text: str) -> None:
        if self.full:
            return
        text = text[:LINE_LIMIT]
        if self.used + len(text) > OUT_LIMIT:
            self._add('(the rest of the report was left out: it is longer than 20 KB)')
            self.full = True
            return
        self.used += len(text) + 1
        self._add(text)

    def _add(self, text: str) -> None:
        if self.collect:
            self.lines.append(text)
        else:
            print(text)

    def flush(self) -> None:
        for text in self.lines:
            print(text)


def run(url: str, steps: list | None, shots: Path | None, watch: bool, note: str, root: Path, env) -> int:
    """Run the check; 0 when everything held, 1 on a failure or a console error, 3 when no browser runs."""
    try:
        exe = browser.find(env)
    except browser.BadSetting as exc:
        print(exc)
        return 2
    if exe is None:
        print(NO_BROWSER)
        return 3
    started = time.monotonic()
    total_end = started + (WATCH_LIMIT if watch else 2.5 * CHECK_LIMIT)  # read now, so a patched CHECK_LIMIT counts too
    attempts = ATTEMPTS if steps is not None and url.startswith('file:') else 1  # only a saved-data check on a project file repeats
    lost = False
    for attempt in range(attempts):
        last = attempt == attempts - 1
        out = Report(collect=True)
        out.line(' '.join(filter(None, [MODE[watch], note])))
        deadline = min(time.monotonic() + (WATCH_LIMIT if watch else CHECK_LIMIT), total_end)
        try:
            code = _attempt(out, exe, url, steps, shots, watch, root, deadline,
                            lambda: not last and time.monotonic() + RETRY_MIN < total_end)
        except SaveLost:
            lost = True  # the browser did not pass the data on: this attempt is dropped, its browser and profile are gone
            continue
        if lost:
            print(LOST)
        out.flush()
        return code
    return 1  # not reached: the last attempt never raises SaveLost


def _attempt(out: Report, exe: str, url: str, steps, shots, watch: bool, root: Path, deadline: float, may_retry) -> int:
    try:
        with browser.launch(exe, watch) as (ws_url, label):
            return _session(out, ws_url, label, url, steps, shots, watch, root, deadline, may_retry)
    except browser.BrowserError as exc:
        out.line(str(exc))
        return 3
    except (ConnectionLost, OSError):  # an OSError here is the window or the socket going away: the same plain line
        out.line(CLOSED)
        return 1
    except CdpError as exc:
        out.line(f'The check stopped: {safe(exc)}.')
        return 1
    except KeyboardInterrupt:
        out.line('The check was stopped. The browser it started has been closed.')
        return 1


def _session(out: Report, ws_url, label, url, steps, shots, watch, root, deadline, may_retry) -> int:
    cdp = Cdp(ws_url, deadline)
    try:
        page = Page(cdp, root, url, watch, shots)
        page.may_retry = may_retry
        err = page.start()
        if err:
            _say(out, False, _load_text(err))
            held = False
        elif steps is None:
            held = _audit(out, page)
        else:
            held = _steps(out, page, steps, deadline, watch)
        cdp.deadline = deadline + SETTLE[watch]  # late errors and the last page get a moment before the summary
        cdp.pump(SETTLE[watch])
        _notes(out, page)
        return _summary(out, page, label, watch, held)
    finally:
        cdp.close()


def _load_text(err: str) -> str:
    if 'ERR_CONNECTION_REFUSED' in err:
        return 'nothing is running at this address; start the app first'
    return f'the page did not load: {err}'


def _notes(out: Report, page: Page) -> None:
    for line in page.take_notes():
        out.line(f'     {safe(line)}')


def _say(out: Report, held: bool, text: str) -> bool:
    out.line(f'{"ok  " if held else "FAIL"} {safe(text)}')
    return held


def _audit(out: Report, page: Page) -> bool:
    """The default check: content, title, and at 360 px no sideways scroll and no cut-off button or link."""
    shown = _content(page)
    if 'text' not in shown:
        held = _say(out, False, 'the page could not be read')
    else:
        has_content = bool(shown.get('text') or shown.get('media'))
        held = _say(out, has_content, 'page shows content' if has_content else 'page is blank: nothing is visible')
        out.line(f'     page says: title "{safe(shown.get("title", ""))[:TITLE_LIMIT]}"')
    page.cdp.pump(0.5)  # late errors of the desktop view arrive (and are read) before the phone view starts
    page.set_size(360, 740)
    err = page.reload()
    if err:
        return _say(out, False, f'360 px: {err}')
    _content(page)
    end = time.monotonic() + AUDIT_SETTLE  # a problem that appears a second after load is caught; the last reading counts
    res = _audit_read(page)
    while time.monotonic() < end and 'sideways' in res:
        page.cdp.pump(0.3)
        res = _audit_read(page)
    if 'sideways' not in res:  # the page script failed or the page is not ready: do not count it as a pass
        return _say(out, False, '360 px: the page could not be read') and held
    if res.get('width', 0) > 361:  # laid out wider than the phone: the viewport line is missing or fixes the width
        held = _say(out, False, NO_VIEWPORT) and held
    elif not res.get('sideways'):
        held = _say(out, True, '360 px: no sideways scroll') and held
    else:
        held = _say(out, False, '360 px: the page scrolls sideways') and held
    cut = res.get('cut') or []
    held = _say(out, not cut, '360 px: no button or link is cut off' if not cut
                else '360 px: page says it is cut off: ' + ', '.join(json.dumps(safe(c), ensure_ascii=False) for c in cut)) and held
    return held


def _audit_read(page: Page) -> dict:
    """One reading of the phone view; a page that changes itself while it is read is read again (3 readings), else {}."""
    for attempt in range(3):
        try:
            return page.act('audit')
        except CdpError as exc:
            if not PAGE_CHANGED.search(str(exc)):
                raise
            if attempt < 2:
                page.cdp.pump(0.3)
    return {}


def _content(page: Page) -> dict:
    """The page's text and pictures, read again for up to 3 s while the page is still drawing."""
    end = time.monotonic() + CONTENT_WAIT
    while True:
        shown = page.act('text')
        if shown.get('text') or shown.get('media') or time.monotonic() >= end:
            return shown
        page.cdp.pump(0.2)


def _steps(out: Report, page: Page, steps: list, deadline: float, watch: bool) -> bool:
    page.check_deadline = deadline  # a new tab or reload may use the time up to the whole check's limit
    held = True
    for n, step in enumerate(steps, 1):
        text = f'{n} {describe(step)}'
        try:
            page.cdp.deadline = min(deadline, time.monotonic() + STEP_LIMIT)
            ok, reason = page.run(step)
            if watch and n < len(steps):
                page.cdp.pump(PACE)
        except ConnectionLost:
            raise  # the window is gone: the check ends, it does not report one failed step after another
        except CdpError as exc:
            _say(out, False, f'{text}: {exc}')
            return False
        held = _say(out, ok, text if ok else f'{text}: {reason}') and held
        _notes(out, page)
    return held


def describe(step: dict) -> str:
    """The step as the person wrote it, for the report line."""
    arg, extra, do = step['arg'], step['extra'], step['do']
    if isinstance(arg, list):
        arg = 'x'.join(str(v) for v in arg)
    elif do in ('see', 'not_see'):
        arg = json.dumps(arg, ensure_ascii=False)
    parts = [do] + ([] if arg is None or arg is True else [str(arg)]) + ([] if extra is None else [json.dumps(extra, ensure_ascii=False)])
    return ' '.join(parts)


def _summary(out: Report, page: Page, label: str, watch: bool, held: bool) -> int:
    if page.console:
        out.line('Console errors (text from the page):')
        for line in page.console:
            out.line(f'  - {line}')
    else:
        out.line('Console errors: none')
    out.line(f'Blocked requests (not sent): {", ".join(page.blocked)}' if page.blocked else 'Blocked requests: none')
    out.line(f'Checked in {label} ({TAIL[watch]}), {" and ".join(page.sizes)}')
    return 0 if held and not page.console else 1
