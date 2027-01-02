"""Tab steps of a check: a reload, a new tab and a switch of tab. Each compares the saved data with what it was before the step
(see browser_storage): a lost save is the browser's fault, and the check is started again where that is allowed."""
from __future__ import annotations

from engine.browser_storage import agree, fresh, lost_save, settled


def reload_step(page) -> tuple[bool, str]:
    before = settled(page)
    err = fresh(page, before, page.reload(), 'reload')
    return (err is None), err or ''


def new_tab_step(page) -> tuple[bool, str]:
    before, origin_tab = settled(page), page.current  # this tab's data, before the new one opens
    page._attach(page.cdp.call('Target.createTarget', {'url': 'about:blank'})['targetId'])
    err = page.navigate(page.url)
    if err is None and agree(page, origin_tab) is False:  # the open tab still holds data this tab lacks: the browser lost it
        lost_save(page)
    else:
        err = fresh(page, before, err, 'tab')  # a start that read old data is still loaded again, once the data has arrived
    return (err is None), err or ''


def switch_tab_step(page, n: int) -> tuple[bool, str]:
    if n > len(page.tabs):
        return False, f'there are only {len(page.tabs)} tabs open'
    left = page.current
    page.current = page.tabs[n - 1]
    page.cdp.call('Page.bringToFront', {}, page.current)  # the watched window shows the tab that was asked for
    if left != page.current and agree(page, left) is False:
        lost_save(page)  # tabs of one origin share their data: still different after the wait is the browser's fault
    return True, ''
