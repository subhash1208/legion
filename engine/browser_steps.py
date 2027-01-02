"""The steps file of `solis browser check`: a JSON list where each object holds one action. All of it is checked before a browser starts."""
from __future__ import annotations
import json, os, re
from pathlib import Path

from engine.browser_paths import inside, is_network, real_local

MAX_STEPS = 60
MAX_BYTES = 200_000
MAX_TEXT = 500
PRESS_KEYS = ('Tab', 'Enter', 'Escape', 'Space', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight')
SHOT_NAME = re.compile(r'[\w.-]{1,60}')
# action -> the exact keys its object has; the first key holds the action's own value
SHAPES = {'fill': ('fill', 'value'), 'choose': ('choose', 'value'), 'storage': ('storage', 'value'), 'value': ('value', 'is'),
          'click': ('click',), 'press': ('press',), 'see': ('see',), 'not_see': ('not_see',), 'reload': ('reload',),
          'size': ('size',), 'new_tab': ('new_tab',), 'tab': ('tab',), 'dialog': ('dialog',), 'shot': ('shot',)}


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _arg(n: int, do: str, raw):
    """The checked own value of an action; ValueError with the step number when it is not allowed."""
    bad = ValueError(f'step {n} ({do}) has a value that is not allowed')
    if do in ('reload', 'new_tab'):
        if raw is not True:
            raise bad
        return None
    if do == 'size':
        if not (isinstance(raw, list) and len(raw) == 2 and all(_int(v) and 200 <= v <= 2000 for v in raw)):
            raise ValueError(f'step {n} (size) must be [width, height], each 200 to 2000')
        return raw
    if do == 'tab':
        if not _int(raw) or raw < 1:
            raise ValueError(f'step {n} (tab) must be a tab number, 1 for the first tab')
        return raw
    if do == 'press' and raw not in PRESS_KEYS:
        raise ValueError(f'step {n} (press) must be one of: {", ".join(PRESS_KEYS)}')
    if do == 'dialog' and raw not in ('accept', 'dismiss'):
        raise ValueError(f'step {n} (dialog) must be accept or dismiss')
    if do == 'shot' and not (isinstance(raw, str) and SHOT_NAME.fullmatch(raw)):
        raise ValueError(f'step {n} (shot) must be a short name of letters, digits, dots or dashes')
    if do in ('press', 'dialog', 'shot'):
        return raw
    if not isinstance(raw, str) or len(raw) > MAX_TEXT or not raw.strip():  # every remaining value here is a selector, text or key
        raise bad
    return raw


def _step(n: int, step) -> dict:
    keys = set(step) if isinstance(step, dict) else set()
    names = [a for a, want in SHAPES.items() if keys == set(want)]
    if len(names) != 1:
        raise ValueError(f'step {n} must hold exactly one action, such as {{"click": "text=Save"}} or {{"see": "Total: 12.00"}}; '
                         'solis browser check --help lists them all')
    do = names[0]
    arg = _arg(n, do, step[SHAPES[do][0]])
    extra = None
    if len(SHAPES[do]) == 2:  # the second key is text the page gets as a value (empty is allowed)
        extra = step[SHAPES[do][1]]
        if not isinstance(extra, str) or len(extra) > MAX_TEXT:
            raise ValueError(f'step {n} ({do}) has a value that is not text of at most {MAX_TEXT} characters')
    return {'do': do, 'arg': arg, 'extra': extra}


def load(path: str, root: Path) -> list[dict]:
    """The checked steps from a JSON file inside the project; ValueError with a plain message when they are not."""
    file = None if is_network(path) else real_local(path if os.path.isabs(path) else os.path.join(root, path))  # unread when refused
    if file is None or not inside(file, root):
        raise ValueError('the steps file must be inside the project folder')
    try:
        size, text = file.stat().st_size, file.read_text(encoding='utf-8-sig')
    except (OSError, ValueError):  # ValueError: the file is not UTF-8 text
        raise ValueError(f'the steps file {path} could not be read') from None
    if size > MAX_BYTES:
        raise ValueError(f'the steps file is larger than {MAX_BYTES // 1000} KB')
    try:
        data = json.loads(text)
    except RecursionError:
        raise ValueError('the steps file is nested too deeply') from None
    except ValueError:
        raise ValueError(f'the steps file {path} is not valid JSON') from None
    if not isinstance(data, list) or not data:
        raise ValueError('the steps file must be a JSON list with at least one step')
    if len(data) > MAX_STEPS:
        raise ValueError(f'the steps file has more than {MAX_STEPS} steps')
    return [_step(n, s) for n, s in enumerate(data, 1)]
