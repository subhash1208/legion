"""Reloads and new tabs. Every tab records, when each document starts, the saved data it started with (an isolated world, so the
page cannot see or change it). A new tab or reload takes S first; if the document that opens started with other data from the
same origin, it was loaded before the data was passed on, and it is loaded again (at most MAX_RELOADS times).
The data format is "<origin> <length>:<hash>", e.g. "http://localhost:8137 42:1a2b3c4d"."""
from __future__ import annotations

from engine.browser_js import STORE_HASH_JS
from engine.browser_ws import CdpError, ConnectionLost

WORLD = 'solis-start'  # the isolated world that records the start of each document
SETTLE = 0.3  # seconds for the last writes to reach the browser before the page opens again
MAX_RELOADS = 2
LATE = 'note: the page opened before the browser had passed on the saved data, so it was loaded again'
RELOADED = 'note: the page started with other saved data than before the reload, so it was loaded again'
CHANGED = 'note: the saved data changed while the page was closing'
START_JS = ('(() => { if (window.top !== window) return; try { window.__solisStart = ' + STORE_HASH_JS +
            '; } catch (e) { window.__solisStart = "unknown"; } })();')


def origin(value: str | None) -> str | None:
    """The origin part of a saved-data value, or None when there is no value."""
    return value.split(' ', 1)[0] if value and value != 'unknown' else None


def forget(page) -> None:
    """Drop the recorded start of the current tab's document: before a load, an old record is never used."""
    for key in [k for k in page.worlds if k[0] == page.current]:
        del page.worlds[key]


def start_hash(page) -> str:
    """The saved data the top document of the current tab started with; 'unknown' when it was not recorded or its context is gone."""
    try:
        frame = page.cdp.call('Page.getFrameTree', {}, page.current).get('frameTree', {}).get('frame', {}).get('id')
        ctx = page.worlds.get((page.current, frame))
        if ctx is None:
            return 'unknown'
        res = page.cdp.call('Runtime.evaluate', {'expression': 'window.__solisStart || "unknown"', 'contextId': ctx,
                                                 'returnByValue': True}, page.current)
    except CdpError as exc:
        if isinstance(exc, ConnectionLost):
            raise  # the window is gone: that ends the check
        return 'unknown'  # "Cannot find context" and the like: the page is changing, so nothing is known
    return res.get('result', {}).get('value') or 'unknown'


def settled(page) -> str | None:
    """S: the saved data of this page, read after a short pause; None when the page cannot be read."""
    page.cdp.pump(SETTLE)
    return page.act('storage_dump').get('data')


def _once(page, text: str) -> None:
    if text not in page.notes:  # each note once per step
        page._note(text)


def fresh(page, before: str | None, err: str | None, kind: str) -> str | None:
    """Load the page again while it started with other data than S, from the same origin. kind 'tab' (a new tab) adds the LATE
    note, 'reload' adds the RELOADED note; CHANGED when the data still moves after the last load. Returns the error text, or None."""
    loads = 0
    while True:
        start = start_hash(page)
        same = origin(start) is not None and origin(start) == origin(before)
        if err or before is None or not same or start == before:
            return err  # unknown, another origin, or the same data: go on at once
        if loads == MAX_RELOADS:
            _once(page, CHANGED)  # the data keeps moving while the page closes: the steps decide
            return err
        page.cdp.pump(SETTLE)
        _once(page, LATE if kind == 'tab' else RELOADED)
        forget(page)
        err = page.reload()
        loads += 1
        if err:
            return err
