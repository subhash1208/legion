"""legion uninstall parts that live on this machine: the Windows user Path or the shell profile, the command, and Legion's folder."""
from __future__ import annotations
import itertools, os, re, shutil, subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import floor
from .command import legion_scripts
from .paths import legion_home

MARK = '# legion: mise shims'  # the block the installer adds to the shell profile
END = '# legion: end mise shims'
DETACHED, NEW_GROUP = 0x00000008, 0x00000200  # Windows: a process that outlives this one and has no console


@dataclass
class Part:
    key: str
    label: str
    remove: Callable[[], list[str]]  # result lines: Removed / Left / Could not


def _text(path: Path) -> str:
    try: return path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError): return ''


def _path_key(entry: str) -> str:
    return os.path.expandvars(entry).casefold().rstrip('\\')


def _user_path(entries: list[str]) -> list[str]:
    """Take the folders Legion added out of the user Path in the registry (Windows only)."""
    import winreg
    want = {_path_key(e) for e in entries}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment', 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            value, kind = winreg.QueryValueEx(key, 'Path')
            parts = value.split(';')
            keep = [e for e in parts if _path_key(e) not in want]
            if len(keep) == len(parts): return ['Left: your Windows Path (the Legion folders are not in it).']
            winreg.SetValueEx(key, 'Path', 0, kind, ';'.join(keep))
    except OSError as e:
        return [f'Could not: change your Windows Path ({e}). Remove the Legion folders from it by hand.']
    return [f'Removed: {len(parts) - len(keep)} folder(s) from your Windows Path.']


def _strip_block(text: str) -> str | None:
    """The text without Legion's marked shims block, or None when there is no such block."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, l in enumerate(lines) if l.strip() == MARK), None)
    end = next((i for i, l in enumerate(lines) if l.strip() == END), None)
    if start is None or end is None or end < start: return None
    return ''.join(lines[:start] + lines[end + 1:])


def _profile(prof: Path) -> list[str]:
    try:
        new = _strip_block(prof.read_text(encoding='utf-8'))
        if new is None: return [f"Left: {prof} (Legion's block is not in it any more)."]
        floor.write_atomic(prof, new, user_file=True)
    except (OSError, UnicodeDecodeError):
        return [f'Could not: remove the Legion block from {prof} (delete the lines from "{MARK}" to "{END}" by hand).']
    return [f'Removed: the Legion block from {prof}.']


def path_part(rec: dict | None) -> Part | None:
    t = (rec or {}).get('tools') or {}
    if os.name == 'nt':
        entries = [str(e) for e in t.get('user_path') or []]
        if not entries: return None
        return Part('path', f'The folders Legion added to your Windows Path ({len(entries)})', lambda: _user_path(entries))
    prof = t.get('profile')
    if not prof or _strip_block(_text(Path(prof))) is None: return None
    return Part('path', 'The mise shims line Legion added to your shell profile', lambda: _profile(Path(prof)))


def _delete_script(p: Path) -> str:
    if os.name != 'nt' or p.suffix.lower() != '.cmd':
        try: p.unlink(); return f'Removed: {p}.'
        except OSError: return f'Could not: remove {p} (delete it by hand).'
    # cmd reads a batch file as it runs, so this one is deleted after this process has exited
    try:
        subprocess.Popen(f'cmd /c ping -n 3 127.0.0.1 >nul & del /f /q "{p}"', creationflags=DETACHED | NEW_GROUP,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError: return f'Could not: remove {p} (delete it by hand).'
    return f'Removed: {p} (it goes once this command ends).'


LEGION_FILES = ('app/VERSION', 'profile.json', 'security.json', 'installed.json')  # 'python' and 'applied.json' are too common
PLUGIN_ONLY_FILES = ('applied.json', 'projects.json')  # a plugin-only install holds these two, and neither alone is enough
# Every top-level name Legion writes in its folder; a plugin-only folder with any other entry is someone's own.
LEGION_NAMES = re.compile(r'(?:app|app\.new|mcp|asks|user-words|python|profile\.json|security\.json|installed\.json'
                          r'|applied\.json|projects\.json|update-check\.json|companions\.json|approvals-asks\.json'
                          r'|memory\.jsonl(?:\.lock|\.corrupt-bak-.*)?)(?:\.\w+\.tmp)?|\.DS_Store')  # \.\w+\.tmp: write_atomic leftovers


def _plugin_only(home: Path) -> bool:
    """True when both plugin-only files are there and no entry is one Legion does not write."""
    try: names = [p.name for p in home.iterdir()]
    except OSError: return False
    return all((home / n).exists() for n in PLUGIN_ONLY_FILES) and all(LEGION_NAMES.fullmatch(n) for n in names)


def _is_legion_home(home: Path) -> bool:
    """True when the folder holds a Legion file or is a plugin-only Legion folder, has no .git entry, and is not the home folder, a folder above it, or a drive root."""
    real, user = home.resolve(), Path.home().resolve()
    if real == user or real.parent == real or real in user.parents: return False
    if (home / '.git').exists(): return False
    return any((home / name).exists() for name in LEGION_FILES) or _plugin_only(home)


def _backup_memory(home: Path) -> tuple[str, bool]:
    """Copy memory.jsonl to the folder above home, never over an existing file: (result line, whether it was saved)."""
    for n in itertools.count(1):
        dst = home.parent / ('legion-memory-backup.jsonl' if n == 1 else f'legion-memory-backup-{n}.jsonl')
        created = False
        try:
            with (home / 'memory.jsonl').open('rb') as src, dst.open('xb') as out:
                created = True  # only a file this call made may be removed on failure
                shutil.copyfileobj(src, out)
        except FileExistsError: continue
        except OSError as e:
            left = ''
            if created:
                try: dst.unlink()
                except OSError: left = f' The partial copy {dst} could not be removed: delete it by hand.'
            return f"Could not: copy what Claude remembers to {dst} ({e}). Legion's folder is kept.{left}", False
        return f'Saved: what Claude remembers, copied to {dst}.', True


def home_part(env, state: dict) -> Part | None:
    """The legion command files, then Legion's folder. state['settings_failed'] keeps both (a second run finishes)."""
    home, scripts = legion_home(env), legion_scripts(env)
    if not (scripts or (home.is_dir() and _is_legion_home(home))): return None
    memory = (home / 'memory.jsonl').is_file() and _is_legion_home(home)
    label = f"The legion command and Legion's folder at {home}" + (', including what Claude remembers' if memory else '')

    def remove() -> list[str]:
        if state['settings_failed']: return [f'Left: {home} (your Claude settings could not be changed, so it is kept).']
        out = []
        if memory:  # copied before anything is deleted: if the copy fails, neither the command nor the folder goes
            line, saved = _backup_memory(home)
            out.append(line)
            if not saved: return out
        out += [_delete_script(p) for p in scripts]
        if home.is_dir() and not _is_legion_home(home):
            out.append(f"Left: {home} (Legion cannot tell that everything in it is Legion's, so it was not deleted).")
        elif home.is_dir():
            try: shutil.rmtree(home); out.append(f"Removed: Legion's folder ({home}).")
            except OSError: out.append(f'Could not remove {home}: close Claude Code and delete it by hand.')
        return out
    return Part('home', label, remove)
