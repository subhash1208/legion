"""solis uninstall parts that live on this machine: the Windows user Path or the shell profile, the command, and Solis's folder."""
from __future__ import annotations
import itertools, os, re, shutil, subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import floor
from .command import solis_scripts
from .paths import custom_home, default_homes, is_own, solis_home

# the blocks the installer adds to the shell profile: this name's, then Legion 0.8's
MARKS = (('# solis: mise shims', '# solis: end mise shims'), ('# legion: mise shims', '# legion: end mise shims'))
TOOL_FILES = ('claude', 'node', 'python', 'solis', 'legion')  # the names a Path folder can keep in use, for the Left lines
LATER = "To remove one later, edit Path in Windows's Environment Variables."
DETACHED, NEW_GROUP = 0x00000008, 0x00000200  # Windows: a process that outlives this one and has no console
WAITING: list[subprocess.Popen] = []  # kept so their pipes stay open until this process ends


@dataclass
class Part:
    key: str
    label: str
    remove: Callable[..., list[str]]  # result lines: Removed / Left / Could not; the path part takes what is already gone (see _usage)


def _text(path: Path) -> str:
    try: return path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError): return ''


def _path_key(entry: str) -> str:
    return os.path.expandvars(entry).casefold().rstrip('\\')


def _usage(folder: Path, mise_gone: bool, commands_gone: bool) -> tuple[bool, list[str]]:
    """(in use, the names it holds). Any file keeps a folder in use; a missing folder is not in use. What this run
    removed can still be on disk for a while: mise's shims (mise_gone) and, on Windows, solis.cmd (commands_gone)."""
    if mise_gone and [p.casefold() for p in folder.parts[-2:]] == ['mise', 'shims']: return False, []
    held = _stems(folder) - ({'solis', 'legion'} if commands_gone else set())
    return bool(held), [n for n in TOOL_FILES if n in held]


def _stems(folder: Path) -> set[str]:
    """Casefolded file stems in folder, without Mac metadata or Claude Code's leftover copies; empty when unreadable."""
    try: return {p.stem.casefold() for p in folder.iterdir()
                 if p.is_file() and p.name != '.DS_Store' and not p.name.casefold().startswith('claude.exe.old.')}
    except OSError: return set()


def _tail(names: list[str], where: str = 'it') -> str:
    """'so claude keeps working.' or 'so node and python keep working.'; the reason when no name is in it."""
    if not names: return f'because other programs in {where} are still used.'
    text = ' and '.join(names) if len(names) < 3 else f'{", ".join(names[:-1])} and {names[-1]}'
    return f"so {text} {'keeps' if len(names) == 1 else 'keep'} working."


def _block_folders(text: str) -> list[Path]:
    """The folders the shell profile block puts on the PATH: mise's shims, ~/.local/bin, and Homebrew's git folder
    when the block has the line that adds it (the Solis line only, which is why the match is anchored)."""
    home = Path.home()
    brew = re.findall(r'^export PATH="\$HOME/\.local/share/mise/shims:\$HOME/\.local/bin:(/[^:"]+):', text, re.M)
    return [home / '.local' / 'share' / 'mise' / 'shims', home / '.local' / 'bin', *map(Path, brew)]


def _user_path(entries: list[str], mise_gone: bool = False, commands_gone: bool = False) -> list[str]:
    """Take the folders Solis added out of the user Path in the registry (Windows only), except those still in use."""
    import winreg
    want = {_path_key(e) for e in entries}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment', 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            value, kind = winreg.QueryValueEx(key, 'Path')
            parts = value.split(';')
            if not any(_path_key(e) in want for e in parts): return ['Left: your Windows Path (the Solis folders are not in it).']
            keep, lines, gone = [], [], 0
            for e in parts:
                if _path_key(e) not in want:
                    keep.append(e)
                    continue
                used, names = _usage(Path(os.path.expandvars(e)), mise_gone, commands_gone)
                if used:
                    keep.append(e)
                    lines.append(f'Left on your Windows Path: {e}, {_tail(names)}')
                else: gone += 1
            if lines: lines.append(LATER)
            if not gone: return lines
            winreg.SetValueEx(key, 'Path', 0, kind, ';'.join(keep))
    except OSError as e:
        return [f'Could not: change your Windows Path ({e}). Remove the Solis folders from it by hand.']
    return [f'Removed: {gone} folder(s) from your Windows Path.', *lines]


def _strip_block(text: str) -> str | None:
    """The text without Solis's marked shims blocks (either name's), or None when there is none."""
    out = None
    for mark, end in MARKS:
        lines = (text if out is None else out).splitlines(keepends=True)
        start = next((i for i, l in enumerate(lines) if l.strip() == mark), None)
        stop = next((i for i, l in enumerate(lines) if l.strip() == end), None)
        if start is None or stop is None or stop < start: continue
        out = ''.join(lines[:start] + lines[stop + 1:])
    return out


def _profile(prof: Path, mise_gone: bool = False, commands_gone: bool = False) -> list[str]:
    try:
        text = prof.read_text(encoding='utf-8')
        new = _strip_block(text)
        if new is None: return [f"Left: {prof} (Solis's block is not in it any more)."]
        uses = [_usage(folder, mise_gone, commands_gone) for folder in _block_folders(text)]
        if any(used for used, _ in uses):  # the whole block stays: its lines put these folders first on the PATH
            names = [n for n in TOOL_FILES if any(n in held for _, held in uses)]
            mark, end = next((m, e) for m, e in MARKS if any(line.strip() == m for line in text.splitlines()))
            why = _tail(names, 'the folders they add')
            return [f'Left: the Solis lines in {prof}, {why} To remove them later, delete the lines from "{mark}" to "{end}".']
        floor.write_atomic(prof, new, user_file=True)
    except (OSError, UnicodeDecodeError):
        return [f'Could not: remove the Solis block from {prof} (delete the lines from "{MARKS[0][0]}" to "{MARKS[0][1]}" by hand).']
    return [f'Removed: the Solis block from {prof}.']


def path_part(rec: dict | None) -> Part | None:
    t = (rec or {}).get('tools') or {}
    if os.name == 'nt':
        entries = [str(e) for e in t.get('user_path') or []]
        if not entries: return None
        return Part('path', 'The folders Solis added to your Windows Path (kept while Claude Code, Node, Python or other programs still use them)',
                    lambda *gone: _user_path(entries, *gone))
    prof = t.get('profile')
    if not prof or _strip_block(_text(Path(prof))) is None: return None
    return Part('path', 'The lines Solis added to your shell profile (kept while Claude Code, Node, Python or other programs still use them)',
                lambda *gone: _profile(Path(prof), *gone))


def _delete_script(p: Path) -> str:
    if os.name != 'nt' or p.suffix.lower() != '.cmd':
        try: p.unlink(); return f'Removed: {p}.'
        except OSError: return f'Could not: remove {p} (delete it by hand).'
    # cmd reads a batch file as it runs, so this one is deleted after this process has exited: "set /p" waits on a pipe
    # that closes only then, however long the rest of the uninstall takes; ping gives the batch file time to end
    try:
        WAITING.append(subprocess.Popen(f'cmd /c set /p x=& ping -n 3 127.0.0.1 >nul & del /f /q "{p}"', creationflags=DETACHED | NEW_GROUP,
                                        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    except OSError: return f'Could not: remove {p} (delete it by hand).'
    return f'Removed: {p} (it goes once this command ends).'


SOLIS_FILES = ('app/VERSION', 'profile.json', 'security.json', 'installed.json')  # 'python' and 'applied.json' are too common
PLUGIN_ONLY_FILES = ('applied.json', 'projects.json')  # a plugin-only install holds these two, and neither alone is enough
# Every top-level name Solis writes in its folder; a plugin-only folder with any other entry is someone's own.
SOLIS_NAMES = re.compile(r'(?:app|app\.new|mcp|asks|user-words|python|profile\.json|security\.json|installed\.json'
                          r'|applied\.json|projects\.json|update-check\.json|companions\.json|approvals-asks\.json|moved-from-legion'
                          r'|memory\.jsonl(?:\.lock|\.corrupt-bak-.*)?)(?:\.\w+\.tmp)?|\.DS_Store')  # \.\w+\.tmp: write_atomic leftovers


def _plugin_only(home: Path) -> bool:
    """True when both plugin-only files are there and no entry is one Solis does not write."""
    try: names = [p.name for p in home.iterdir()]
    except OSError: return False
    return all((home / n).exists() for n in PLUGIN_ONLY_FILES) and all(SOLIS_NAMES.fullmatch(n) for n in names)


def _is_solis_home(home: Path) -> bool:
    """True when the folder holds a Solis file or is a plugin-only Solis folder, has no .git entry, and is not the home folder, a folder above it, or a drive root."""
    real, user = home.resolve(), Path.home().resolve()
    if real == user or real.parent == real or real in user.parents: return False
    if (home / '.git').exists(): return False
    return any((home / name).exists() for name in SOLIS_FILES) or _plugin_only(home)


def _backup_memory(home: Path) -> tuple[str, bool]:
    """Copy memory.jsonl to the folder above home, never over an existing file: (result line, whether it was saved)."""
    for n in itertools.count(1):
        dst = home.parent / ('solis-memory-backup.jsonl' if n == 1 else f'solis-memory-backup-{n}.jsonl')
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
            return f"Could not: copy what Claude remembers to {dst} ({e}). Solis's folder is kept.{left}", False
        return f'Saved: what Claude remembers, copied to {dst}.', True


def solis_folders(env) -> list[Path]:
    """The folder in use, and the other default folder when that one is Solis's too. A custom folder is the only one."""
    use = solis_home(env)
    if custom_home(env): return [use]
    return [use, *(p for p in default_homes() if p != use and is_own(p))]


def _memory_to_save(folders: list[Path], use: Path) -> list[Path]:
    """The folders whose memory.jsonl must be saved before deletion: the one in use, then any other that differs from it."""
    out, first = [], None
    for h in sorted(folders, key=lambda h: h != use):
        f = h / 'memory.jsonl'
        if not f.is_file(): continue
        try: data = f.read_bytes()
        except OSError: out.append(h); continue  # the copy reports the failure and nothing is deleted
        if first is None or data != first: out.append(h)
        if first is None: first = data
    return out


def home_part(env, state: dict) -> Part | None:
    """The solis command files, then Solis's folders. state['settings_failed'] keeps both (a second run finishes)."""
    use, scripts, folders = solis_home(env), solis_scripts(env), solis_folders(env)
    homes = [h for h in folders if h.is_dir() and _is_solis_home(h)]
    if not (scripts or homes): return None
    mems = _memory_to_save(homes, use)
    where = ' and '.join(str(h) for h in homes) or str(use)
    label = f"The solis command and Solis's folder{'s' if len(homes) > 1 else ''} at {where}" + (', including what Claude remembers' if mems else '')

    def remove() -> list[str]:
        if state['settings_failed']: return [f'Left: {where} (your Claude settings could not be changed, so it is kept).']
        out = []
        for h in mems:  # copied before anything is deleted: if a copy fails, neither the command nor the folders go
            line, saved = _backup_memory(h)
            out.append(line)
            if not saved: return out
        out += [_delete_script(p) for p in scripts]
        for home in folders:
            if not home.is_dir(): continue
            if not _is_solis_home(home):
                out.append(f"Left: {home} (Solis cannot tell that everything in it is Solis's, so it was not deleted).")
                continue
            try: shutil.rmtree(home); out.append(f"Removed: Solis's folder ({home}).")
            except OSError: out.append(f'Could not remove {home}: close Claude Code and delete it by hand.')
        return out
    return Part('home', label, remove)
