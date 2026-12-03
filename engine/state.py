"""The run state: <project>/.legion/state.yaml. Only `legion run` writes it."""
import datetime
from pathlib import Path

from engine import miniyaml
from installer.floor import write_atomic

SCHEMA = 1
STATUSES = ('running', 'waiting', 'paused', 'stuck', 'done')
STAGE_STATUSES = ('pending', 'active', 'done', 'skipped')


class StateError(Exception):
    pass


def path(project) -> Path:
    return Path(project) / '.legion' / 'state.yaml'


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def _check(data):
    if not isinstance(data, dict) or data.get('status') not in STATUSES or not isinstance(data.get('stages'), list) \
            or not data['stages'] or not all(isinstance(s, dict) and s.get('slug') and s.get('status') in STAGE_STATUSES
                                             for s in data['stages']):
        raise ValueError('it is missing the stage list or a status')


def load(project) -> dict | None:
    p = path(project)
    if not p.exists():
        return None
    try:
        data = miniyaml.load(p.read_text(encoding='utf-8-sig'))
        _check(data)
    except (OSError, ValueError, miniyaml.YamlError) as exc:
        raise StateError(f'The run state ({p}) could not be read ({exc}).') from exc
    return data


def save(project, data) -> None:
    data['updated_at'] = now()
    write_atomic(path(project), miniyaml.dump(data))
