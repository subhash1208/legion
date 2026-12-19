"""The run state: <project>/.legion/state.yaml. Only `legion run` writes it."""
from __future__ import annotations
import datetime
import os
from pathlib import Path

from engine import miniyaml
from installer import paths
from installer.floor import write_atomic

SCHEMA = 1
STATUSES = ('running', 'waiting', 'paused', 'stuck', 'done')
STAGE_STATUSES = ('pending', 'active', 'done', 'skipped')


class StateError(Exception):
    pass


def path(project) -> Path:
    return Path(project) / '.legion' / 'state.yaml'


def find_project(env, cwd=None) -> Path:
    """CLAUDE_PROJECT_DIR when set; else the nearest folder at or above cwd holding .legion/state.yaml, then .legion/; else cwd.
    Claude's Bash keeps its cd between calls and gets no CLAUDE_PROJECT_DIR, so a subfolder must still find the run."""
    if env.get('CLAUDE_PROJECT_DIR'):
        return Path(env['CLAUDE_PROJECT_DIR'])
    here = Path(cwd or os.getcwd())
    home, legion = Path.home().resolve(), paths.legion_home(env).resolve()
    for marker in ('state.yaml', ''):
        for d in (here, *here.parents):
            own = d / '.legion'
            # the user's home folder and Legion's own folder are never a project; stop before climbing past them
            if d.resolve() == home or own.resolve() == legion:
                break
            if (own / marker).exists():
                return d
    return here


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


# key -> allowed types
FIELDS = {'run_id': str, 'request': str, 'work_type': str, 'waiting_for': (str, type(None)), 'current': (str, type(None)),
          'approvals': list, 'nudges': int, 'progress_mark': str, 'paused': (dict, type(None)),
          'started_at': str, 'updated_at': str, 'stuck_reason': (str, type(None))}


def _check(data):
    if not isinstance(data, dict):
        raise ValueError('it is not a list of settings')
    data.setdefault('stuck_reason', None)  # runs saved before this field existed
    for key, kind in FIELDS.items():
        if key not in data:
            raise ValueError(f'"{key}" is missing')
        if not isinstance(data[key], kind) or isinstance(data[key], bool):
            raise ValueError(f'"{key}" has the wrong kind of value')
    if data.get('status') not in STATUSES:
        raise ValueError('"status" is missing or unknown')
    stages = data.get('stages')
    # a state made only by `legion run approve` has no stages and is done
    if not isinstance(stages, list) or (not stages and data['status'] != 'done') or not all(
            isinstance(s, dict) and isinstance(s.get('slug'), str) and isinstance(s.get('phase'), str)
            and s.get('status') in STAGE_STATUSES for s in stages):
        raise ValueError('the stage list is missing or incomplete')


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
