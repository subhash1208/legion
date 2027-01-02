"""The onboarding answers, kept in <SOLIS_HOME>/profile.json. Only the solis command, the installer and hooks
write it: Claude cannot write Solis's folder (settings-guard)."""
from __future__ import annotations
import datetime, json, re
from pathlib import Path

from .floor import write_json_atomic

SCHEMA = 1


def _text(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[^\x00-\x1f<>]{1,40}", value) or not value.strip() \
            or not value.isprintable():
        raise ValueError('must be 1 to 40 characters, without <, > or hidden characters')
    return value.strip()


def _choice(*options: str):
    def parse(value: str) -> str:
        if value not in options:
            raise ValueError('must be ' + ' or '.join(options))
        return value
    return parse


def _bool(value: str) -> bool:
    low = value.strip().lower()
    if low in ('yes', 'true', 'on', '1'): return True
    if low in ('no', 'false', 'off', '0'): return False
    raise ValueError('must be yes or no')


def _folder(value: str) -> str:
    if not value.strip() or len(value) > 400 or re.search(r"[\x00-\x1f]", value):
        raise ValueError('must be a folder path or repo address on one line')
    return value.strip()


# What the user may set by name; `machine` and `onboarded` are written by the command itself.
FIELDS = {'agent_name': _text, 'user_name': _text, 'address': _text, 'plan': _choice('pro', 'max'),
          'approvals': _choice('needed', 'strict'), 'lite': _bool, 'watch': _bool, 'project': _folder}


def parse_pairs(pairs) -> dict:
    """The validated name=value pairs; raises ValueError with the message to show the person."""
    changes = {}
    for pair in pairs:
        name, sep, value = pair.partition('=')
        if not sep or name not in FIELDS:
            raise ValueError(f'I do not know "{pair}". You can set: {", ".join(FIELDS)} (as name=value).')
        try:
            changes[name] = FIELDS[name](value)
        except ValueError as exc:
            raise ValueError(f'{name} {exc}.') from None
    return changes


def path(home: Path) -> Path:
    return home / 'profile.json'


def read(home: Path) -> dict | None:
    """The profile, or None when it is missing or cannot be read."""
    try:
        data = json.loads(path(home).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write(home: Path, data: dict) -> None:
    data = {**data, 'schema': SCHEMA}
    if not data.get('onboarded') and all(data.get(k) for k in ('agent_name', 'address', 'plan')):
        data['onboarded'] = datetime.date.today().isoformat()
    write_json_atomic(path(home), data)
