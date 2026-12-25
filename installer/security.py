"""Security mode: chosen in the terminal, recorded in LEGION_HOME, applied to user settings only."""
from __future__ import annotations
import copy, datetime, json, shutil
from pathlib import Path

from . import receipt
from .floor import FloorError, read_settings, write_json_atomic
from .paths import claude_home, legion_home
from .prereqs import platform_kind
from .steps import Context, Outcome, Status, Step

RERUN = 'Run the installer again in a terminal (or pass --security automatic|manual|sandboxed) to choose.'
REMOTE = "Away from your computer? A remote desktop app lets you reach its terminal."
LATER = ('You can tighten security from chat any time. Loosening it needs a command you run yourself in a '
         'terminal (`legion security <mode>`). ' + REMOTE)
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


def write_record(home: Path, mode: str, scope: str = 'user', kept: list[str] | None = None, by: str = 'installer') -> None:
    rec = {'mode': mode, 'scope': scope, 'chosen_at': datetime.date.today().isoformat(), 'by': by}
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


def _section(settings: dict, name: str) -> dict:
    sec = settings.get(name)
    return sec if isinstance(sec, dict) else {}


def befores(old: dict, new: dict) -> dict:
    """For each permissions/sandbox key that changed: its value before, or absent. Uninstall puts these back."""
    out = {}
    for section in ('permissions', 'sandbox'):
        was, now = _section(old, section), _section(new, section)
        for key in dict.fromkeys([*was, *now]):
            if key not in was: out[f'{section}.{key}'] = {'absent': True}
            elif key not in now or was[key] != now[key]: out[f'{section}.{key}'] = {'before': was[key]}
    return out


def restore(settings: dict, befores: dict) -> tuple[dict, list[str]]:
    """Settings with each key from befores() put back, or deleted when it was absent. (settings, keys changed)"""
    out, changed = copy.deepcopy(settings), []
    for dotted, state in befores.items():
        section, _, key = dotted.partition('.')
        if not isinstance(state, dict): continue
        if state.get('absent'):
            sec = out.get(section)
            if not isinstance(sec, dict) or key not in sec: continue
            del sec[key]
            if not sec: del out[section]
        else:
            sec = out.setdefault(section, {})
            if not isinstance(sec, dict) or (key in sec and sec[key] == state.get('before')): continue
            sec[key] = state.get('before')
        changed.append(dotted)
    return out, changed


def from_claude_env(env) -> bool:
    """True when Claude Code runs this: its variables are set, even empty. Env only: the cloud setup script has no terminal."""
    return 'CLAUDE_CODE_CHILD_SESSION' in env or 'CLAUDECODE' in env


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
    asked, current = mode, settings_rank(settings)
    if from_claude_env(ctx.env) and RANK[mode] < (RANK['manual'] if current is None else current):
        mode = 'manual'  # Claude ran this installer: it may tighten a fresh computer, never loosen it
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
        if path.exists() and not backup.exists():
            shutil.copy2(path, backup)
            receipt.note(home, backup=[str(backup)])
        write_json_atomic(path, merged, user_file=True)
        receipt.note(home, security=befores(settings, merged))
    write_record(home, mode, kept=clash)  # last, so a failed settings write leaves no record
    if mode != asked:
        return Outcome(Status.DONE, f'Manual mode is set.{note} Claude ran this installer, so it could not pick {asked}. '
                                    f'To choose it yourself, run in your own terminal: legion security {asked}')
    return Outcome(Status.DONE, f'{mode.capitalize()} mode is set.{note} {LATER}')


STEP = Step('security', 'Choose how much Claude does on its own',
            'You pick one of three modes; nothing is chosen for you.', False, step_security)


# Strictness, least to most strict. An unrecorded mode counts as the strictest, so Claude can only ever tighten.
RANK = {'automatic': 0, 'sandboxed': 1, 'manual': 2}
NAMES = {'automatic': 'Automatic', 'sandboxed': 'Sandboxed (locked box)', 'manual': 'Manual'}


def settings_rank(settings: dict) -> int | None:
    """How strict a settings file is by itself: auto mode, sandbox on, or manual; None when it says nothing."""
    perms = settings.get('permissions') if isinstance(settings.get('permissions'), dict) else {}
    sandbox = settings.get('sandbox') if isinstance(settings.get('sandbox'), dict) else {}
    if perms.get('defaultMode') == 'auto': return RANK['automatic']
    if sandbox.get('enabled'): return RANK['sandboxed']
    if perms.get('defaultMode') in ('default', 'manual'): return RANK['manual']
    return None


def change(home: Path, claude_dir: Path, mode: str, *, from_claude: bool, kind: str,
           project: Path | None = None, confirm=None) -> tuple[int, str]:
    """(exit code, plain message). 0 done, 2 not possible here, 3 loosening refused (Claude asked, or not confirmed)."""
    if mode not in available_modes(kind):
        return 2, NO_SANDBOX_WINDOWS if kind == 'windows' else NO_SANDBOX_WSL1 if kind == 'wsl1' else f'"{mode}" is not available here.'
    if project and mode == 'automatic':
        return 2, 'Automatic mode only works for all projects; run `legion security automatic` in your terminal.'
    path = (project / '.claude' / 'settings.local.json') if project else claude_dir / 'settings.json'
    try:
        settings = read_settings(path)
        user = settings if not project else read_settings(claude_dir / 'settings.json')
    except FloorError as e:
        return 2, f'{path}: {e}'
    # The current strictness comes from the record AND the files themselves, stricter wins: the record's folder can
    # be pointed elsewhere by whoever runs the command, the settings file being changed cannot lie about itself.
    rec = read_record(home)
    known = [r for r in (RANK.get(rec['mode']) if rec else None, settings_rank(user)) if r is not None]
    current = max(known) if known else RANK['manual']
    if project and settings_rank(settings) is not None:
        current = max(current, settings_rank(settings))  # a project file can make it stricter, never lower the floor
    if RANK[mode] < current:
        if from_claude:
            return 3, (f'Loosening security has to be done by you in your own terminal: `legion security {mode}`'
                       + (f' --project {project}' if project else '') + '. This is so text Claude reads can never talk '
                       'it into loosening your security. ' + REMOTE)
        if confirm and not confirm(f'This loosens security to {NAMES[mode]} mode. Type yes to go ahead: '):
            return 3, 'Not changed.'
    try:
        if not project and mode == 'automatic' and auto_disabled(settings):
            return 2, 'Automatic mode is turned off in your settings or by your organization.'
        merged, _ = apply_mode(settings, mode, overwrite=True)
        if mode != 'sandboxed' and isinstance(merged.get('sandbox'), dict) and merged['sandbox'].get('enabled'):
            merged['sandbox']['enabled'] = False
    except (FloorError, ModeError) as e:
        return 2, f'{path}: {e}'
    if merged != settings:
        backup = path.with_name(path.name + '.legion-backup')
        if path.exists() and not backup.exists():
            shutil.copy2(path, backup)
            receipt.note(home, backup=[str(backup)])
        write_json_atomic(path, merged, user_file=not project)  # a project file is not followed through a link
        if project:
            from engine import asks  # lazy, as in legion_cli: user-level changes never need the engine
            receipt.note(home, project_security={asks.project_key(project): befores(settings, merged)})
        else:
            receipt.note(home, security=befores(settings, merged))
    where = f'for {project} only' if project else 'for all your projects'
    if not project:
        write_record(home, mode, by='chat' if from_claude else 'terminal')
    return 0, f'{NAMES[mode]} mode is set {where}. Open a new Claude Code session for it to take effect.'


def describe(home: Path) -> str:
    rec = read_record(home)
    if not rec:
        return 'Security mode: not chosen yet. Run `legion security automatic|manual|sandboxed` in your terminal.'
    return f"Security mode: {NAMES.get(rec['mode'], rec['mode'])}, for all your projects, chosen on {rec.get('chosen_at', '?')}."
