"""The setup record: <project>/.solis/setup.yaml. What Solis set up for this project and what the user answered."""
from __future__ import annotations
import os, re, stat
from pathlib import Path

from engine import miniyaml, state
from installer.floor import write_atomic

SCHEMA = 1
FIELDS = {'schema', 'kind', 'set_up_at', 'answer', 'skills', 'set_up_run', 'install_said'}
CODE_SUFFIXES = {'.js', '.ts', '.jsx', '.tsx', '.py', '.java', '.go', '.rs', '.rb', '.cs', '.cpp', '.c', '.kt',
                 '.swift', '.php', '.sh', '.ps1', '.tf', '.hcl', '.bicep', '.h', '.hpp', '.cc', '.scala', '.dart',
                 '.ex', '.exs', '.vue', '.svelte', '.mjs', '.cjs', '.sql'}
SKIP_DIRS = {'.git', '.solis', '.legion', '.claude', 'node_modules', 'dist', 'build', '.next', 'target', 'vendor',
             '__pycache__', '.venv', 'venv', 'docs'}
MAX_DEPTH = 8


def path(project) -> Path:
    return state.folder(project) / 'setup.yaml'


def detection(project) -> Path:
    return state.folder(project) / 'initialization/workspace-detection/workspace-detection.md'


def load(project) -> dict:
    p = path(project)
    try:
        data = miniyaml.load(p.read_text(encoding='utf-8-sig')) if p.exists() else {}
    except (OSError, ValueError, miniyaml.YamlError):
        return {}  # a broken record reads as not set up; the next save rewrites it
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in FIELDS}


def save(project, data: dict) -> None:
    write_atomic(path(project), miniyaml.dump({**data, 'schema': SCHEMA}))


def is_junction(path) -> bool:
    """A Windows junction (os.path.isjunction needs 3.12): a reparse point that is not a symlink. False elsewhere."""
    if os.name != 'nt':
        return False
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return bool(st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT) and not stat.S_ISLNK(st.st_mode)


def _linked(path) -> bool:
    return path.is_symlink() or is_junction(path)


def code_files(project, keep=None, skip=SKIP_DIRS, depth=MAX_DEPTH):
    """The files under the project that keep(name) accepts, not under the folders named in skip, down to depth folders.
    Linked folders, junctions included, are never entered."""
    root = Path(project)
    keep = keep or (lambda name: Path(name).suffix in CODE_SUFFIXES)
    for dirpath, dirnames, filenames in os.walk(root):
        level = len(Path(dirpath).relative_to(root).parts)
        if level > depth:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d not in skip and not _linked(Path(dirpath) / d)]
        for f in filenames:
            if keep(f):
                yield Path(dirpath) / f


def has_code(project) -> bool:
    return any(True for _ in code_files(project))


def kind_from_detection(project) -> str | None:
    p = detection(project)
    try:
        lines = [l.strip() for l in p.read_text(encoding='utf-8-sig').splitlines() if l.strip()]
    except (OSError, UnicodeDecodeError):
        return None
    m = re.fullmatch(r'kind:\s*(greenfield|brownfield)', lines[0]) if lines else None
    return m.group(1) if m else None


def record_done(project, kind: str | None, run_id: str | None = None) -> None:
    data = load(project)
    first = not (run_id and data.get('set_up_run') == run_id and data.get('set_up_at'))
    data.update(kind=kind, set_up_at=state.now() if first else data['set_up_at'], set_up_run=run_id)
    save(project, data)
