"""Copy an old ~/.legion folder to ~/.solis. The old folder is never changed, so a failed run leaves the install working."""
from __future__ import annotations
import json, os, shutil, stat
from pathlib import Path
from typing import Mapping

from .paths import OWN_FILES, custom_home, default_homes, is_own

COPY_NAME = '.solis.new-from-legion'  # the copy's name; a leftover of an earlier run with this name is replaced
MARK = 'moved-from-legion'  # the copy's record of the version that moved it
PLUGIN_JSON = Path(__file__).resolve().parents[1] / '.claude-plugin' / 'plugin.json'
SKIP = shutil.ignore_patterns('app.new', '*.tmp')  # half-built app copies and temp files are not settings


def _empty_dir(folder: Path) -> bool:
    return folder.is_dir() and not any(folder.iterdir())


def _is_link(path: Path) -> bool:
    """True for a symlink or a Windows junction, which must never be followed."""
    try: return os.path.islink(path) or getattr(os.lstat(path), 'st_reparse_tag', 0) != 0
    except OSError: return False


def _clear_readonly(func, path: str, _exc) -> None:
    """rmtree handler: a read-only file (node_modules on Windows) is made writable, then removed again."""
    try:
        if not _is_link(path): os.chmod(path, stat.S_IWRITE)  # chmod would change the target of a link
        func(path)
    except OSError:
        pass  # left behind; the next run replaces the copy by name


def _remove(folder: Path) -> None:
    if _is_link(folder):  # only the link goes, never what it points to
        try: (os.rmdir if os.name == 'nt' else os.unlink)(folder)
        except OSError: pass  # left behind; the next run replaces the copy by name
    elif folder.exists(): shutil.rmtree(folder, onerror=_clear_readonly)


def _check(old: Path, copy: Path) -> None:
    """Raise OSError unless every settings file that exists in the old folder is byte-equal in the copy."""
    for name in (*OWN_FILES, 'python'):
        src = old / name
        if src.is_file() and (copy / name).read_bytes() != src.read_bytes():
            raise OSError(f'{name} was not copied intact')


def _version() -> str:
    try: return json.loads(PLUGIN_JSON.read_text(encoding='utf-8'))['version']
    except (OSError, ValueError, KeyError): return 'unknown'


def _reason(e: OSError | shutil.Error) -> str:
    """The first reason only, at most 200 characters."""
    text = str(e.args[0][0][-1]) if isinstance(e, shutil.Error) else (e.strerror or str(e))
    return text[:200]


def pending(env: Mapping[str, str]) -> bool:
    """True when move() would copy the old folder now, so the old folder is still the one in use."""
    new, old = default_homes()
    return not custom_home(env) and is_own(old) and not is_own(new) and (not new.exists() or _empty_dir(new))


def move(env: Mapping[str, str], dry_run: bool) -> str:
    """Copy ~/.legion to ~/.solis when the old folder is ours and the new one is free. A line for the user, or ''."""
    if custom_home(env): return ''  # a custom folder is the user's choice; nothing to move
    new, old = default_homes()
    if not is_own(old): return ''
    if is_own(new):
        return '' if (new / MARK).exists() else 'Solis already has settings in ~/.solis, so nothing was copied from ~/.legion.'
    if new.exists() and not _empty_dir(new):
        return 'The folder ~/.solis already exists and is not Solis\'s, so your settings stay in ~/.legion.'
    if dry_run: return 'Would copy your settings from ~/.legion to ~/.solis.'
    copy = new.with_name(COPY_NAME)
    try:
        _remove(copy)
        shutil.copytree(old, copy, symlinks=True, ignore=SKIP)
        _check(old, copy)
        (copy / MARK).write_text(_version() + '\n', encoding='utf-8')
        if new.exists(): new.rmdir()  # the empty folder is replaced
        os.replace(copy, new)
    except (OSError, shutil.Error) as e:
        _remove(copy)
        return f'Could not copy your settings to ~/.solis ({_reason(e)}), so Solis keeps using ~/.legion. Run the installer again to retry.'
    return ('Copied your settings from ~/.legion to ~/.solis. The old folder is kept. '
            'Chats that are already open still use it, so close them.')
