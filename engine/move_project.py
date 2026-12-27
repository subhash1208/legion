"""Renames an old <project>/.legion folder to .solis when that is safe. When anything is unsure, nothing changes."""
from __future__ import annotations
import hashlib, os, re, subprocess, sys
from pathlib import Path

from engine import miniyaml, skill_install, state
from engine.skill_install import _is_junction
from installer import paths

GIT_BUSY = ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'BISECT_LOG', 'rebase-merge', 'rebase-apply')
IGNORE_OLD = ('.legion', '.legion/', '/.legion', '/.legion/')
LISTED_MAX = 2000  # more files than this under .legion: git is not asked, nothing moves
LINE = ("Renamed this project's .legion folder to .solis, the new name. "
        'If the project uses git, it will show as renamed files; nothing was committed.')


class _Stop(Exception):
    """A reason to leave the project alone; not an error."""


def move(project, env) -> str:
    """Rename <project>/.legion to .solis. The line for the user, or '' when nothing changed."""
    project, undo = Path(project), []
    try:
        plan = _plan(project, env)
        _apply(project, plan, undo)
    except _Stop:
        return ''
    except Exception as exc:  # a rename or write that failed is put back
        print(f'[move_project] {exc}', file=sys.stderr)
        _undo(undo)
        return ''
    return _line(plan)


def _plan(project: Path, env) -> dict:
    """Every check and the new bytes, with no write. Raises _Stop when anything is unsure."""
    legion, home = project / state.OLD, Path.home().resolve()
    homes = {Path(h).resolve() for h in (*paths.default_homes(), paths.solis_home(env))}
    if paths.custom_home(env):
        homes.add(Path(paths.custom_home(env)).resolve())
    if project.resolve() in homes | {home} or not legion.is_dir() or legion.is_symlink() or _is_junction(legion):
        raise _Stop()
    if legion.resolve() in homes or os.path.lexists(project / state.NEW):
        raise _Stop()
    if not any(os.path.lexists(legion / name) for name in state.OWN) or _open_run(project):
        raise _Stop()
    git = _git_dirs(project, home)
    if git and any(os.path.lexists(git[0] / name) for name in GIT_BUSY):
        raise _Stop()
    skills = _skills(project)
    moved = {old.name: (new.name, files[0][1], files[0][2]) for old, new, files in skills}
    return {'skills': skills, 'setup': _setup(project, moved), 'ignore': _ignore_plan(project, git, skills)}


def _open_run(project: Path) -> bool:
    """True when the run in the old folder is not finished, or cannot be read."""
    try:
        run = state.load(project)
    except state.StateError:
        return True
    return run is not None and run['status'] != 'done'


def _git_dirs(project: Path, home: Path):
    """(the real git folder, the repository root) of the nearest .git, or None outside git."""
    for d in (project, *project.parents):
        dot = d / '.git'
        if dot.is_file():  # a worktree or submodule: the real git folder is named inside the file
            m = re.search(r'^gitdir:[ \t]*(.+?)[ \t\r]*$', dot.read_text(encoding='utf-8', errors='replace'), re.M)
            if not m:
                raise _Stop()
            return d / m.group(1), d
        if dot.is_dir():
            return dot, d
        if d.resolve() == home:
            break
    return None


def _exclude(git: Path) -> Path:
    """The exclude file git reads: a worktree's shared folder is named in its commondir file."""
    common = git / 'commondir'
    shared = (git / common.read_text(encoding='utf-8').strip()).resolve() if common.is_file() else git
    return shared / 'info' / 'exclude'


def _linked(p: Path) -> bool:
    return p.is_symlink() or _is_junction(p)


def _rewrite(f: Path, old: str, new: str):
    """(old bytes, new bytes) of a skill file under its new name, or None when it is not a plain file with the old marker."""
    if f.is_symlink() or not f.is_file():
        return None
    before = f.read_bytes()
    try:
        text = before.decode('utf-8')
    except UnicodeDecodeError:
        return None
    text, named = re.subn(rf'^name: {re.escape(old)}([ \t\r]*)$', rf'name: {new}\1', text, count=1, flags=re.M)
    text, marked = re.subn('^' + re.escape(skill_install.OLD_MARKER), skill_install.MARKER, text, count=1, flags=re.M)
    return (before, text.encode('utf-8')) if named and marked else None


def _skills(project: Path) -> list:
    """(old folder, new folder, [(file name, old bytes, new bytes)]) for each generated skill to rename."""
    root = project / '.claude' / 'skills'
    if _linked(project / '.claude') or not root.is_dir() or _linked(root):
        return []
    out = []
    for d in sorted(root.iterdir()):
        if not d.name.startswith('legion-') or not d.is_dir() or d.is_symlink() or _is_junction(d):
            continue
        new = 'solis-' + d.name[len('legion-'):]
        if not skill_install.NAME.match(new) or os.path.lexists(root / new):
            continue
        main = _rewrite(d / 'SKILL.md', d.name, new)
        if main is None:
            continue
        files = [('SKILL.md', *main)]
        if os.path.lexists(d / 'SKILL.proposed.md'):
            proposal = _rewrite(d / 'SKILL.proposed.md', d.name, new)
            if proposal is None:
                continue
            files.append(('SKILL.proposed.md', *proposal))
        out.append((d, root / new, files))
    return out


def _setup(project: Path, moved: dict):
    """(old bytes, new bytes) of setup.yaml with the renamed skills, or None when none is recorded."""
    f = project / state.OLD / 'setup.yaml'
    if not moved or not os.path.lexists(f):
        return None
    if f.is_symlink():
        raise _Stop()
    before = f.read_bytes()
    try:
        data = miniyaml.load(before.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError, miniyaml.YamlError):
        raise _Stop() from None
    skills = data.get('skills') if isinstance(data, dict) else None
    if not isinstance(skills, list):
        return None
    changed = False
    for e in skills:
        if isinstance(e, dict) and isinstance(e.get('name'), str) and e['name'] in moved:
            new_name, old_text, new_text = moved[e['name']]
            if e.get('sha1') == hashlib.sha1(skill_install._lf(old_text)).hexdigest():  # an edited team copy keeps its hash
                e['sha1'] = hashlib.sha1(skill_install._lf(new_text)).hexdigest()
            e.update(name=new_name, path=f'{skill_install.TARGET}/{new_name}/SKILL.md')
            changed = True
    return (before, miniyaml.dump(data).encode('utf-8')) if changed else None


def _old_lines(text: str) -> list[str]:
    """The lines that name .legion, comments left out."""
    return [ln for ln in text.splitlines() if '.legion' in ln and not ln.startswith('#')]


def _ignore(text: str) -> str:
    """The text with a .solis line after each exact .legion line; line ends and a missing final newline stay."""
    eol = '\r\n' if '\r\n' in text else '\n'
    lines = re.findall(r'[^\n]*\n|[^\n]+', text)  # each line keeps its own line end
    present = {line.rstrip('\r\n') for line in lines}
    out = []
    for line in lines:
        out.append(line)
        bare = line.rstrip('\r\n')
        new = bare.replace('legion', 'solis')
        if bare in IGNORE_OLD and new not in present:
            present.add(new)
            if not line[len(bare):]:  # the last line has no line end: add one, and leave none at the end
                out.append(eol)
            out.append(new + line[len(bare):])
    return ''.join(out)


def _ignore_plan(project: Path, git, skills: list) -> list:
    """(file, old bytes, new bytes) for each ignore file that gets a .solis line. Raises _Stop when a file that git ignores now
    would show after the rename: one under .legion, or one of a skill that gets a new name."""
    files = [project / '.gitignore'] + ([_exclude(git[0])] if git else [])
    plan = []
    for f in files:
        if not os.path.lexists(f):
            continue
        if f.is_symlink() or not f.is_file():
            raise _Stop()
        before = f.read_bytes()
        try:
            text = before.decode('utf-8')
        except UnicodeDecodeError:
            raise _Stop() from None
        if any(line not in IGNORE_OLD for line in _old_lines(text)):  # a rule with .legion in it that is not the exact line
            raise _Stop()
        after = _ignore(text).encode('utf-8')
        if after != before:
            plan.append((f, before, after))
    if git is None:  # outside git no ignore rule can apply
        return plan
    moves = [(p, state.NEW + p[len(state.OLD):]) for p in ([] if plan else _listed(project / state.OLD))]  # a new line is enough
    for old, new, _ in skills:
        here, there = old.relative_to(project).as_posix(), new.relative_to(project).as_posix()
        moves += [(f'{here}/{p[len(old.name) + 1:]}', f'{there}/{p[len(old.name) + 1:]}') for p in _listed(old)]
    if moves:
        _check_git(project, git, moves)
    return plan


def _listed(folder: Path) -> list[str]:
    """Every file under the folder as a posix path that starts with the folder's name; links count as files. Stops above LISTED_MAX."""
    out = []
    for dirpath, dirnames, filenames in os.walk(folder):
        here = Path(dirpath)
        for name in filenames + [d for d in dirnames if os.path.islink(here / d)]:
            out.append((here / name).relative_to(folder.parent).as_posix())
            if len(out) > LISTED_MAX:
                raise _Stop()
    return out


def _check_git(project: Path, git, moves: list) -> None:
    """Raise _Stop when git ignores a file under its old path that it would not ignore under its new one."""
    old, new = zip(*moves)
    try:
        run = subprocess.run(['git', '-c', 'core.fsmonitor=false', 'check-ignore', '--no-index', '-z', '--stdin'], cwd=project,
                             capture_output=True, timeout=5,
                             input=b''.join(p.encode('utf-8') + b'\0' for p in (*old, *new)))
    except subprocess.TimeoutExpired:
        raise _Stop() from None
    except (OSError, subprocess.SubprocessError):
        return _fallback(project, git)
    if run.returncode not in (0, 1):
        return _fallback(project, git)
    ignored = set(run.stdout.decode('utf-8').split('\0'))
    if any(p in ignored and n not in ignored for p, n in zip(old, new)):
        raise _Stop()


def _fallback(project: Path, git) -> None:
    """Without git's answer: stop when a .gitignore up to the repository root or the exclude file names legion at all."""
    dirs = (project, *project.parents)
    files = [d / '.gitignore' for d in dirs[:dirs.index(git[1]) + 1]] + [_exclude(git[0])]
    texts = [f.read_text(encoding='utf-8', errors='replace') for f in files if os.path.lexists(f)]
    if any('legion' in line and not line.startswith('#') for t in texts for line in t.splitlines()):
        raise _Stop()


def _line(plan: dict) -> str:
    """LINE, plus what else changed."""
    text = LINE
    if plan['skills']:
        text += ' Its generated skills are now named solis-...'
    for f, _, _ in plan['ignore']:
        text += ' .gitignore got a matching line.' if f.name == '.gitignore' else ' .git/info/exclude got a matching line.'
    return text


def _apply(project: Path, plan: dict, undo: list) -> None:
    """Make the changes in order: ignore files first, since they only gain a line; each one appends the step that puts it back."""
    for f, before, after in plan['ignore']:
        _put(f, before, after, undo)
    legion, solis = project / state.OLD, project / state.NEW
    os.rename(legion, solis)
    undo.append(lambda: os.rename(solis, legion))
    for old, new, files in plan['skills']:
        os.rename(old, new)
        undo.append(lambda a=new, b=old: os.rename(a, b))
        for name, before, after in files:
            _put(new / name, before, after, undo)
    if plan['setup']:
        _put(solis / 'setup.yaml', *plan['setup'], undo)


def _put(f: Path, before: bytes, after: bytes, undo: list) -> None:
    undo.append(lambda: f.write_bytes(before))
    f.write_bytes(after)


def _undo(undo: list) -> None:
    for step in reversed(undo):
        try:
            step()
        except OSError as exc:
            print(f'[move_project] could not put a file back: {exc}', file=sys.stderr)
