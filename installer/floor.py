"""Safety floor: deny rules merged into the user's settings.json without touching anything else."""
from __future__ import annotations
import copy, json, os, re, shutil, stat, tempfile
from pathlib import Path, PurePath

from . import prereqs, receipt
from .paths import claude_home, solis_home
from .steps import Context, Outcome, Status, Step


SOLIS_BACKUP = '.solis-backup'  # suffix of the settings copy kept before Solis first edits it
OLD_BACKUP = '.legion-backup'  # the same copy made by Legion 0.8 and earlier; it counts as done


class FloorError(Exception):
    """The settings file has a shape we will not edit; the message says why in plain words."""


def load_floor() -> dict[str, list[str]]:
    return json.loads((Path(__file__).parent / 'data' / 'floor.json').read_text(encoding='utf-8'))


def floor_rules() -> list[str]:
    return list(dict.fromkeys(r for rules in load_floor().values() for r in rules))


def abs_rule(path: PurePath) -> str:
    """Edit rule for an absolute path: `//` + path (docs/hook-rules.md). Windows D:/x becomes //d/x.
    # shortcut: the docs give no Windows form; verify against Claude Code before relying on it."""
    return 'Edit(/' + re.sub(r'^([A-Za-z]):', lambda m: '/' + m[1].lower(), path.as_posix()) + ')'


def custom_rules(env) -> list[str]:
    """Protect settings and the security record in custom config folders; the defaults are in floor.json."""
    rules = []
    if claude_home(env) != Path.home() / '.claude': rules.append(abs_rule(claude_home(env) / 'settings*.json'))
    if solis_home(env) != Path.home() / '.solis':
        rules += [abs_rule(solis_home(env) / n) for n in ('security.json', 'python')]
    return rules


def write_atomic(path: Path, text: str, user_file: bool = False) -> None:
    """Write next to the target, then replace, so a crash never leaves half a file.

    user_file: the user's settings or profile. A symlink is written through and the mode is kept.
    Solis's own state leaves this off, so a planted link there is replaced, never followed.
    """
    if user_file: path = Path(os.path.realpath(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        if user_file: os.chmod(tmp, _user_mode(path))
        os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise


def _user_mode(path: Path) -> int:
    try: return stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError: pass
    if path.name in ('settings.json', 'settings.local.json'): return 0o600  # new settings stay private, as mkstemp makes them
    umask = os.umask(0)  # read-and-restore: the process umask is the only source of the default
    os.umask(umask)
    return 0o666 & ~umask


def write_json_atomic(path: Path, obj, user_file: bool = False) -> None:
    write_atomic(path, json.dumps(obj, indent=2, ensure_ascii=False) + '\n', user_file)


def merge_floor(settings: dict, rules: list[str]) -> tuple[dict, list[str]]:
    out = copy.deepcopy(settings)
    perms = out.setdefault('permissions', {})
    if not isinstance(perms, dict):
        raise FloorError('"permissions" is not an object')
    deny = perms.setdefault('deny', [])
    if not isinstance(deny, list):
        raise FloorError('"permissions.deny" is not a list')
    added = [r for r in dict.fromkeys(rules) if r not in deny]
    deny.extend(added)
    return out, added


FORK_KEY = 'CLAUDE_CODE_FORK_SUBAGENT'  # "0": Claude waits for a helper agent instead of starting it in the background


def merge_fork(settings: dict) -> tuple[dict, bool]:
    """Settings with the helper setting off in env, unless the user set the key (to any value). (settings, whether added)"""
    out = copy.deepcopy(settings)
    env = out.setdefault('env', {})
    if not isinstance(env, dict):
        raise FloorError('"env" is not an object')
    if FORK_KEY in env:
        return out, False
    env[FORK_KEY] = '0'
    return out, True


def unmerge_floor(settings: dict, rules: list[str]) -> tuple[dict, list[str]]:
    """Settings without the given deny rules; an emptied deny list or permissions object is dropped. (settings, rules removed)"""
    out = copy.deepcopy(settings)
    perms = out.get('permissions')
    if not isinstance(perms, dict) or not isinstance(perms.get('deny'), list): return out, []
    deny = perms['deny']
    removed = [r for r in dict.fromkeys(rules) if r in deny]
    if not removed: return out, []
    perms['deny'] = [r for r in deny if r not in rules]
    if not perms['deny']: del perms['deny']
    if not perms: del out['permissions']
    return out, removed


def unmerge_fork(settings: dict, force: bool) -> tuple[dict, bool]:
    """Settings without the helper setting, when forced or still "0"; an emptied env object is dropped. (settings, whether removed)"""
    out = copy.deepcopy(settings)
    env = out.get('env')
    if not isinstance(env, dict) or FORK_KEY not in env: return out, False
    if not force and env[FORK_KEY] != '0': return out, False
    del env[FORK_KEY]
    if not env: del out['env']
    return out, True


def read_settings(path: Path) -> dict:
    """Missing or empty file is an empty object. Invalid JSON or a non-object raises FloorError."""
    if not path.exists(): return {}
    text = path.read_text(encoding='utf-8-sig')
    if not text.strip(): return {}
    try:
        data = json.loads(text)
    except ValueError:
        raise FloorError(f'{path} is not valid JSON. Fix or delete it, then run the installer again.')
    if not isinstance(data, dict):
        raise FloorError(f'{path} does not hold a JSON object. Fix or delete it, then run the installer again.')
    return data


def find_pin(ctx: Context) -> str | Outcome:
    """The absolute path (forward slashes, so Git Bash runs it) of the Python 3.9+ the hooks should use, or a Problem."""
    need = f'Python {prereqs._dotted(prereqs.MIN_PYTHON)} or newer'
    found = prereqs.find_python(ctx.run)
    if not found: return Outcome(Status.FAILED, f'no {need} was found for the hooks. {prereqs.BOOTSTRAP}')
    r = ctx.run.run([found[0], '-c', 'import sys; print(sys.executable)'], timeout=30)
    exe = r.out.strip().replace('\\', '/') if r.code == 0 else ''
    if not re.match(r'(/|[A-Za-z]:/)', exe):
        return Outcome(Status.FAILED, f'could not find the full path of {found[0]} ({need}) to pin the hooks to it.')
    if not prereqs._version(ctx.run, [exe, '--version'], prereqs.MIN_PYTHON):
        return Outcome(Status.FAILED, f'the Python at {exe} does not run, or is older than {need}. {prereqs.BOOTSTRAP}')
    return exe


def backup_once(home: Path, path: Path) -> None:
    """Keep one copy of the user's file before Solis first edits it; an old Legion copy counts as that copy."""
    if not path.exists() or path.with_name(path.name + SOLIS_BACKUP).exists() or path.with_name(path.name + OLD_BACKUP).exists(): return
    backup = path.with_name(path.name + SOLIS_BACKUP)
    shutil.copy2(path, backup)
    receipt.note(home, backup=[str(backup)])


def step_floor(ctx: Context) -> Outcome:
    path = claude_home(ctx.env) / 'settings.json'
    try:
        merged, added = merge_floor(read_settings(path), floor_rules() + custom_rules(ctx.env))
        merged, fork = merge_fork(merged)
    except FloorError as e:
        msg = str(e)
        if str(path) not in msg: msg = f'{path}: {msg}. Fix or delete it, then run the installer again.'
        return Outcome(Status.FAILED, msg)
    except (OSError, UnicodeDecodeError) as e:
        return Outcome(Status.FAILED, f'could not read {path} ({e}). Fix or delete it, then run the installer again.')
    pin = find_pin(ctx)
    if isinstance(pin, Outcome): return pin
    pin_file = solis_home(ctx.env) / 'python'
    try: new_pin = pin_file.read_text(encoding='utf-8').strip() != pin
    except (OSError, UnicodeDecodeError): new_pin = True
    if not added and not fork and not new_pin: return Outcome(Status.ALREADY)
    dry = ctx.options.dry_run
    done = []
    if added or fork:
        if not dry:
            backup_once(solis_home(ctx.env), path)
            write_json_atomic(path, merged, user_file=True)
            receipt.note(solis_home(ctx.env), floor_rules=added, fork_env=fork or None)
    if added:
        done.append(f'{"Would add" if dry else "Added"} {len(added)} safety rules to {path}.')
    if fork:
        done.append(f'{"Would set" if dry else "Set"} {FORK_KEY}=0 in {path}: helpers now finish before Claude carries on, '
                    'because Solis turns off Claude Code\'s fork mode.')
    if new_pin:
        if not dry: write_atomic(pin_file, pin + '\n')
        done.append(f'{"Would pin" if dry else "Pinned"} the hooks to {pin} in {pin_file}.')
    return Outcome(Status.DONE, ' '.join(done))


STEP = Step('floor', 'Add the safety floor',
            'These rules stop Claude from reading your secrets, wiping folders, force-pushing or loosening its own permissions. It also pins the hooks to your Python 3.9 or newer.',
            True, step_floor)
