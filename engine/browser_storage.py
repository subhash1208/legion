"""Reloads and new tabs. Every tab records, when each document starts, the saved data it started with (an isolated world, so the
page cannot see or change it). A new tab or reload takes S first. If the document that opens started with other data from the
same origin, that is either an old state (data seen before, or empty: the browser has not passed the write on yet, so load
again with growing pauses for up to WAIT_SAVED seconds) or the app's own write (a new state: one load, then stop).
The data format is "<origin> <length>:<hash>", e.g. "http://localhost:8137 42:1a2b3c4d"."""
from __future__ import annotations

import time

from engine.browser_js import STORE_HASH_JS
from engine.browser_ws import CdpError, ConnectionLost

WORLD = 'solis-start'  # the isolated world that records the start of each document
SETTLE = 0.3  # seconds for the last writes to reach the browser before the page opens again
PAUSES = (0.3, 0.6, 1.2, 2.0)  # the pauses before each further load of a page that started with an old state; the last repeats
WAIT_SAVED = 3.0  # seconds after S was read for the browser to pass the saved data on; nothing was seen to arrive later than about 1 s
EMPTY = ' 0:1505'  # the end of the record of an empty store (hash of no data)
LATE = 'note: the page opened before the browser had passed on the saved data, so it was loaded again'
RELOADED = 'note: the page started with other saved data than before the reload, so it was loaded again'
TIMEOUT = ("note: the browser did not pass on the saved data within 3 seconds; a missing entry after this may not be the app's fault")


# Why a fresh browser and not a pause or an own tab: with Fetch interception on, a file page's saved data is cut off from the
# browser for its whole life. GitHub, 80 rounds per variant over four systems: as it is 4 lost; own tab 1; 1.5 s pause 6;
# without Fetch 0; localhost 0. Never late: it stays cut off, so only a new browser helps.
class SaveLost(Exception):
    """The browser never passed the saved data on within WAIT_SAVED: the check may start again in a fresh browser."""


def lost_save(page) -> None:
    """The browser lost the save: a file page of the project starts again, any other page gets the TIMEOUT note."""
    retry = getattr(page, 'may_retry', None)
    if retry and retry():
        raise SaveLost()
    _once(page, TIMEOUT)


def agree(page, other: str) -> bool | None:
    """Live check: the current tab and the other open tab (same origin) hold the same data. True at once or once they agree
    within WAIT_SAVED; False when they still differ after that; None when they cannot be compared."""
    end = time.monotonic() + WAIT_SAVED
    while True:
        mine = page.act('storage_dump').get('data')
        saved, page.current = page.current, other
        try:
            theirs = page.act('storage_dump').get('data')
        finally:
            page.current = saved
        if mine is None or theirs is None or origin(mine) != origin(theirs):
            return None
        if mine == theirs:
            return True
        if time.monotonic() >= end:
            return False
        page.cdp.pump(0.1)
CHANGED = 'note: the saved data changed while the page was closing'
START_JS = ('(() => { if (window.top !== window) return; try { window.__solisStart = ' + STORE_HASH_JS +
            '; } catch (e) { window.__solisStart = "unknown"; } })();')


def origin(value: str | None) -> str | None:
    """The origin part of a saved-data value, or None when there is no value."""
    return value.split(' ', 1)[0] if value and value != 'unknown' else None


def is_empty(value: str) -> bool:
    return value.endswith(EMPTY)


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
    """S: the saved data of this page, read after a short pause, and the time it was read; None when the page cannot be read."""
    page.cdp.pump(SETTLE)
    data = page.act('storage_dump').get('data')
    if data:
        page.seen.add(data)  # a state the browser has shown: an old state, if a page starts with it later
        page.saved_at = time.monotonic()
    return data


def _once(page, text: str) -> None:
    if text not in page.notes:  # each note once per step
        page._note(text)


def fresh(page, before: str | None, err: str | None, kind: str) -> str | None:
    """Load the page again while it started with an old state of the same origin; stop after one load for an app's own write.
    kind 'tab' (a new tab) or 'reload' picks the note. Returns the error text, or None."""
    if err or before is None:
        return err
    since = getattr(page, 'saved_at', None) or time.monotonic()
    limit = getattr(page, 'check_deadline', None) or page.cdp.deadline
    page.cdp.deadline = min(limit, max(page.cdp.deadline, time.monotonic() + WAIT_SAVED + 2))  # the step may take this long
    loads = 1  # the step itself loaded the page once
    while True:
        start = start_hash(page)
        if start == 'unknown' or origin(start) != origin(before):
            return err  # nothing known, or another origin: go on at once
        if start == before:
            if loads > 1:
                _once(page, f'{LATE if kind == "tab" else RELOADED} (after {time.monotonic() - since:.1f} s)')
            return err
        old = is_empty(start) or start in page.seen
        page.seen.add(start)
        elapsed = time.monotonic() - since
        if not old:
            _once(page, CHANGED)  # a state never seen before: the app's own write while the page closed
            return err
        if elapsed >= WAIT_SAVED:
            lost_save(page)  # repeats the check in a fresh browser, or on the last attempt the steps decide
            return err
        page.cdp.pump(min(PAUSES[min(loads - 1, len(PAUSES) - 1)], max(0.0, WAIT_SAVED - elapsed)))
        forget(page)
        err = page.reload()
        loads += 1
        if err:
            return err
