"""The record of what Legion installed (installed.json in LEGION_HOME), so uninstall removes exactly that."""
from __future__ import annotations
import json, logging
from pathlib import Path

from . import floor

FILE = 'installed.json'
VERSION = 1
log = logging.getLogger(__name__)


def path(home: Path) -> Path:
    return home / FILE


def read(home: Path) -> dict | None:
    """The record, or None when it is missing, damaged or from another version. Never raises."""
    try:
        data = json.loads(path(home).read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log.warning('ignoring damaged %s: %s', path(home), e)
        return None
    if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != VERSION:
        log.warning('ignoring %s: not a version %d record', path(home), VERSION)
        return None
    return data


def _leaf(value) -> bool:
    """A security "before" entry: {"before": v} or {"absent": True}. It is kept whole, so the first one wins."""
    return isinstance(value, dict) and set(value) <= {'before', 'absent'}


def _unique(values: list) -> list:
    """The values without repeats, in order: the first occurrence wins."""
    out = []
    for x in values:
        if x not in out: out.append(x)
    return out


def _merge(old: dict, new: dict) -> dict:
    out = dict(old)
    for key, value in new.items():
        if value is None or value in ([], {}): continue
        if key not in out:
            out[key] = _unique(value) if isinstance(value, list) else value
        elif isinstance(out[key], dict) and isinstance(value, dict) and not (_leaf(out[key]) or _leaf(value)):
            out[key] = _merge(out[key], value)
        elif isinstance(out[key], list) and isinstance(value, list):
            out[key] = _unique(out[key] + value)
        elif isinstance(out[key], bool) and isinstance(value, bool):
            out[key] = out[key] or value
        # any other value: the one already written stays
    return out


def note(home: Path, **parts) -> bool:
    """Merge parts into the record and save it when the text changes. True when saved. Never raises."""
    try:
        data = _merge(read(home) or {'version': VERSION}, parts)
        if data == {'version': VERSION} and not path(home).exists(): return False  # nothing recorded: leave no file
        text = json.dumps(data, indent=2, ensure_ascii=False) + '\n'
        try: current = path(home).read_text(encoding='utf-8')
        except OSError: current = None
        if current == text: return False
        floor.write_atomic(path(home), text)
        return True
    except (OSError, TypeError, ValueError) as e:
        log.warning('could not save %s: %s', path(home), e)  # install goes on; uninstall may miss this record
        return False
