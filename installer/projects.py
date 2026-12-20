"""The folders where Legion has been used, kept in LEGION_HOME/projects.json, and what Legion left in each."""
from __future__ import annotations
import json, os
from pathlib import Path

from .floor import write_atomic

FILE = 'projects.json'


def path(home: Path) -> Path:
    return home / FILE


def load(home: Path) -> dict:
    """{key: {"path", "first_seen", "last_used"}}; a missing or damaged file counts as empty."""
    try:
        data = json.loads(path(home).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('folders'), dict):
        return {}
    return {key: {k: v for k, v in entry.items() if k not in ('first_seen', 'last_used') or isinstance(v, str)}
            for key, entry in data['folders'].items()
            if isinstance(entry, dict) and isinstance(entry.get('path'), str)}


def record(home: Path, folder, today: str) -> bool:
    """Note the folder as used today. Writes only when the file would change; True when it wrote. Never raises."""
    try:
        from engine import asks
        key = asks.project_key(folder)
        folders = load(home)
        if not path(home).exists():  # first run: the folders that already have saved approvals count as used
            folders = {k: {'path': k, 'first_seen': today, 'last_used': today} for k in asks.read_store(home)['projects']}
        entry = folders.get(key)
        if entry is None:
            folders[key] = {'path': str(folder), 'first_seen': today, 'last_used': today}
        else:
            entry.update(path=str(folder), last_used=today)
        text = json.dumps({'version': 1, 'folders': folders}, indent=2, ensure_ascii=False) + '\n'
        try:
            if path(home).read_text(encoding='utf-8') == text:
                return False
        except OSError:
            pass
        write_atomic(path(home), text)
        return True
    except Exception:  # noting a folder is a bonus; it must never stop a chat
        return False


def traces(folder: str, approvals: dict) -> list[str]:
    """What Legion left in the folder: run files, project skills, saved approvals (approvals: the store's projects)."""
    from engine import asks
    base = Path(folder)
    out = []
    if (base / '.legion').is_dir():
        out.append('run files (.legion)')
    if any(p.is_dir() for p in (base / '.claude' / 'skills').glob('legion-*')):
        out.append('project skills')
    entry = approvals.get(asks.project_key(folder))
    n = sum(len(entry.get(k) or []) for k in ('exact', 'patterns')) if isinstance(entry, dict) else 0
    if n > 0:
        out.append(f'{n} saved approval{"s" if n != 1 else ""}')
    return out


def report(home: Path) -> list[str]:
    """The lines `legion projects` prints, most recently used first."""
    from engine import asks
    folders = load(home)
    if not folders:
        return ['Legion has not noted any folders yet. It notes a folder each time you open Claude there.']
    approvals = asks.read_store(home)['projects']
    items = sorted(folders.values(), key=lambda e: e['path'])
    items = sorted(items, key=lambda e: e.get('last_used') or '', reverse=True)
    width = max(len(e['path']) for e in items)
    n = len(items)
    lines = [f'Legion has been used in {n} folder{"s" if n != 1 else ""} (most recent first):', '']
    for entry in items:
        lines.append(f'  {entry["path"]:<{width}}  last used {entry.get("last_used") or "unknown"}')
        if not os.path.isdir(entry['path']):
            lines.append('      folder gone')
        else:
            left = traces(entry['path'], approvals)
            lines.append('      left here: ' + (', '.join(left) or 'nothing'))
    return lines


def count(home: Path) -> int:
    return len(load(home))
