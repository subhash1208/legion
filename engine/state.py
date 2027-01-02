"""The run state: <project>/.solis/state.yaml, or the old .legion/ until its run ends. Only `solis run` writes it."""
from __future__ import annotations
import datetime
import os
from pathlib import Path

from engine import miniyaml
from installer import paths
from installer.floor import write_atomic

SCHEMA = 1
NEW, OLD = '.solis', '.legion'
# what Solis keeps in its project folder; a .legion without any of these is not ours
OWN = ('state.yaml', 'setup.yaml', 'deploy.yaml', 'documents.json', 'code-versions', 'runs', 'memory', 'initialization',
       'ideation', 'inception', 'construction', 'operation')
STATUSES = ('running', 'waiting', 'paused', 'stuck', 'done')
STAGE_STATUSES = ('pending', 'active', 'done', 'skipped')
COUNTS = ('reviews', 'reopens', 'reopen_limit')  # per stage, see run_cli
DOC_KEYS = {'path', 'artifact', 'kind', 'stage', 'changed', 'changed_count', 'written_again_by', 'sha'}  # a run's document entry
MARKS = ('reopen_asked', 'reopen_put')  # a send-back was refused; then the user was asked about it (see run_cli)


class StateError(Exception):
    pass


def _legion_ours(project: Path) -> bool:
    """True when <project>/.legion is a folder holding at least one of Solis's own entries."""
    return (project / OLD).is_dir() and any(os.path.lexists(project / OLD / n) for n in OWN)


def both_folders(project) -> bool:
    """True when the project has an own .legion and a .solis folder."""
    p = Path(project)
    return _legion_ours(p) and os.path.lexists(p / NEW)


def folder_name(project) -> str:
    """The project's own folder name: the old .legion while it is ours and .solis is missing, or has no run file while .legion has one."""
    p = Path(project)
    if not _legion_ours(p):
        return NEW
    if not os.path.lexists(p / NEW) or (os.path.lexists(p / OLD / 'state.yaml') and not os.path.lexists(p / NEW / 'state.yaml')):
        return OLD
    return NEW


def folder(project) -> Path:
    return Path(project) / folder_name(project)


def path(project) -> Path:
    return folder(project) / 'state.yaml'


def find_project(env, cwd=None) -> Path:
    """CLAUDE_PROJECT_DIR when set; else the nearest folder at or above cwd holding a state file in .solis/ or .legion/, then either folder; else cwd.
    Claude's Bash keeps its cd between calls and gets no CLAUDE_PROJECT_DIR, so a subfolder must still find the run."""
    if env.get('CLAUDE_PROJECT_DIR'):
        return Path(env['CLAUDE_PROJECT_DIR'])
    here = Path(cwd or os.getcwd())
    home = Path.home().resolve()
    settings = {p.resolve() for p in paths.default_homes()} | {paths.solis_home(env).resolve()}
    for marker in ('state.yaml', ''):
        for d in (here, *here.parents):
            # the user's home folder and Solis's own folders are never a project; stop before climbing past them
            if d.resolve() == home or any((d / n).resolve() in settings for n in (NEW, OLD)):
                break
            if any((d / n / marker).exists() for n in (NEW, *([OLD] if _legion_ours(d) else []))):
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
    # a state made only by `solis run approve` has no stages and is done
    if not isinstance(stages, list) or (not stages and data['status'] != 'done') or not all(
            isinstance(s, dict) and isinstance(s.get('slug'), str) and isinstance(s.get('phase'), str)
            and s.get('status') in STAGE_STATUSES for s in stages):
        raise ValueError('the stage list is missing or incomplete')
    # counts are optional: runs saved before they existed have none
    if any(k in s and (not isinstance(s[k], int) or isinstance(s[k], bool)) for s in stages for k in COUNTS):
        raise ValueError('a stage count is not a whole number')
    if any(k in s and not isinstance(s[k], bool) for s in stages for k in MARKS):
        raise ValueError('a stage reopen mark is not yes or no')


def load(project) -> dict | None:
    p = path(project)
    if not p.exists():
        return None
    try:
        data = miniyaml.load(p.read_text(encoding='utf-8-sig'))
        _check(data)
    except (OSError, ValueError, miniyaml.YamlError) as exc:
        raise StateError(f'The run state ({p}) could not be read ({exc}).') from exc
    if not _documents_ok(data.get('documents')):  # a damaged list reads as unknown
        data['documents'] = None
    return data


def _entry_ok(e) -> bool:
    if not (isinstance(e, dict) and DOC_KEYS <= e.keys() and isinstance(e['path'], str)):
        return False
    changed, count = e['changed'], e['changed_count']
    return (changed is None or (isinstance(changed, list) and all(isinstance(p, str) for p in changed))) \
        and (count is None or (isinstance(count, int) and not isinstance(count, bool)))


def _documents_ok(value) -> bool:
    return value is None or (isinstance(value, list) and all(_entry_ok(e) for e in value))


def save(project, data) -> None:
    data['updated_at'] = now()
    write_atomic(path(project), miniyaml.dump(data))
