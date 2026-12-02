"""Security mode: chosen in the terminal, recorded in LEGION_HOME, applied to user settings only."""
import copy, datetime, json, shutil
from pathlib import Path

from .floor import FloorError, read_settings, write_json_atomic
from .paths import claude_home, legion_home
from .prereqs import platform_kind
from .steps import Context, Outcome, Status, Step

RERUN = 'Run the installer again in a terminal (or pass --security automatic|manual|sandboxed) to choose.'
LATER = ('You can tighten security from chat any time. Loosening it needs a command you run yourself in a '
         'terminal (coming with Legion), so it cannot be done from your phone.')
NO_SANDBOX_WINDOWS = ('The locked-box (sandboxed) mode does not run on plain Windows. You can install WSL2 and use '
                      'it there. Meanwhile the safety rules and Legion hooks still apply in the other two modes.')
NO_SANDBOX_WSL1 = 'The locked-box (sandboxed) mode needs WSL2; this is WSL1. The safety rules and hooks still apply.'


class ModeError(Exception):
    """The settings file has a shape we will not edit; the message says why in plain words."""


def load_modes() -> dict:
    return json.loads((Path(__file__).parent / 'data' / 'modes.json').read_text(encoding='utf-8'))


def detect_kind(env) -> str:
    kind = platform_kind(env)
    if kind == 'linux':  # shortcut: WSL1 = 'microsoft' without 'wsl2' in /proc/version; replace if a better signal is documented
        try: low = Path('/proc/version').read_text(errors='replace').lower()
        except OSError: low = ''
        if 'microsoft' in low: return 'wsl1'
    return kind


def available_modes(kind: str) -> list[str]:
    return [m for m, d in load_modes().items() if kind in d['platforms']]


def auto_disabled(settings: dict) -> bool:
    """The only documented signal: disableAutoMode = "disable" (top level or under permissions).
    shortcut: an admin's managed settings are not read, upgrade when the managed file paths are verified."""
    perms = settings.get('permissions')
    return 'disable' in (settings.get('disableAutoMode'), perms.get('disableAutoMode') if isinstance(perms, dict) else None)


def record_path(home: Path) -> Path:
    return home / 'security.json'


def read_record(home: Path) -> dict | None:
    try:
        data = json.loads(record_path(home).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get('mode') else None


def write_record(home: Path, mode: str, scope: str = 'user', kept: list[str] | None = None) -> None:
    rec = {'mode': mode, 'scope': scope, 'chosen_at': datetime.date.today().isoformat(), 'by': 'installer'}
    if kept: rec['kept'] = kept
    write_json_atomic(record_path(home), rec)


def apply_mode(settings: dict, mode: str, overwrite: bool = False) -> tuple[dict, list[str]]:
    """Add the mode's keys. A different existing user value is kept unless overwrite. Returns (new, changed)."""
    out, changed = copy.deepcopy(settings), []
    for section, vals in load_modes()[mode]['settings'].items():
        sec = out.setdefault(section, {})
        if not isinstance(sec, dict): raise ModeError(f'"{section}" is not an object')
        for k, v in vals.items():
            if isinstance(v, list):
                cur = sec.setdefault(k, [])
                if not isinstance(cur, list): raise ModeError(f'"{section}.{k}" is not a list')
                new = [x for x in v if x not in cur]
                cur.extend(new)
                if new: changed.append(f'{section}.{k}')
            elif k not in sec or (overwrite and sec[k] != v):
                sec[k] = v
                changed.append(f'{section}.{k}')
    return out, changed


def conflicts(settings: dict, mode: str) -> list[str]:
    """Keys where the user already holds a different value."""
    out = []
    for section, vals in load_modes()[mode]['settings'].items():
        sec = settings.get(section)
        if isinstance(sec, dict):
            out += [f'{section}.{k}' for k, v in vals.items() if not isinstance(v, list) and k in sec and sec[k] != v]
    return out


def _choose_mode(ctx: Context, kind: str, settings: dict) -> tuple[str | None, Outcome | None]:
    ui, avail = ctx.ui, available_modes(kind)
    if auto_disabled(settings): avail = [m for m in avail if m != 'automatic']
    if kind == 'windows': ui.say(NO_SANDBOX_WINDOWS)
    if kind == 'wsl1': ui.say(NO_SANDBOX_WSL1)
    if 'automatic' not in avail:
        ui.say('Automatic mode is turned off in your settings or by your organization, so it is not offered. Manual is the closest choice.')
    wanted = ctx.options.security
    if wanted:
        if wanted not in avail:
            return None, Outcome(Status.FAILED, f'"{wanted}" is not available here. Choose one of: {", ".join(avail)}.')
        return wanted, None
    modes = load_modes()
    mode = ui.choose('How much should Claude do without asking?', [(m, modes[m]['explain']) for m in avail])
    if mode is None: return None, Outcome(Status.SKIPPED, f'no security mode chosen, so none was set. {RERUN}')
    return mode, None


def step_security(ctx: Context) -> Outcome:
    home, path = legion_home(ctx.env), claude_home(ctx.env) / 'settings.json'
    if read_record(home): return Outcome(Status.ALREADY)
    try:
        settings = read_settings(path)
    except FloorError as e:
        return Outcome(Status.FAILED, str(e) if str(path) in str(e) else f'{path}: {e}. Fix or delete it, then run the installer again.')
    except (OSError, UnicodeDecodeError) as e:
        return Outcome(Status.FAILED, f'could not read {path} ({e}). Fix or delete it, then run the installer again.')
    mode, early = _choose_mode(ctx, detect_kind(ctx.env), settings)
    if early: return early
    try:
        merged, changed = apply_mode(settings, mode)
        clash = conflicts(settings, mode)
        if clash and ctx.ui.interactive and not ctx.options.assume_yes and ctx.ui.ask_yes_no(
                f'You already set {", ".join(clash)} differently. Replace it with the {mode} value?'):
            merged, changed = apply_mode(settings, mode, overwrite=True)
            clash = []
    except ModeError as e:
        return Outcome(Status.FAILED, f'{path}: {e}. Fix or delete it, then run the installer again.')
    note = f' Kept your current setting for {", ".join(clash)}.' if clash else ''
    if ctx.options.dry_run:
        return Outcome(Status.DONE, f'Would set {mode} mode ({", ".join(changed) or "no settings changes"}) in {path}.{note}')
    if changed:
        backup = path.with_name(path.name + '.legion-backup')
        if path.exists() and not backup.exists(): shutil.copy2(path, backup)
        write_json_atomic(path, merged)
    write_record(home, mode, kept=clash)  # last, so a failed settings write leaves no record
    return Outcome(Status.DONE, f'{mode.capitalize()} mode is set.{note} {LATER}')


STEP = Step('security', 'Choose how much Claude does on its own',
            'You pick one of three modes; nothing is chosen for you.', False, step_security)
