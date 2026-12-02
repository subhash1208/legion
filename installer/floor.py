"""Safety floor: deny rules merged into the user's settings.json without touching anything else."""
import copy, json, os, re, shutil, tempfile
from pathlib import Path, PurePath

from .paths import claude_home, legion_home
from .steps import Context, Outcome, Status, Step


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
    if legion_home(env) != Path.home() / '.legion': rules.append(abs_rule(legion_home(env) / 'security.json'))
    return rules


def write_json_atomic(path: Path, obj) -> None:
    """Write next to the target, then replace, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(obj, f, indent=2, ensure_ascii=False)
            f.write('\n')
        os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise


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


def step_floor(ctx: Context) -> Outcome:
    path = claude_home(ctx.env) / 'settings.json'
    try:
        merged, added = merge_floor(read_settings(path), floor_rules() + custom_rules(ctx.env))
    except FloorError as e:
        msg = str(e)
        if str(path) not in msg: msg = f'{path}: {msg}. Fix or delete it, then run the installer again.'
        return Outcome(Status.FAILED, msg)
    except (OSError, UnicodeDecodeError) as e:
        return Outcome(Status.FAILED, f'could not read {path} ({e}). Fix or delete it, then run the installer again.')
    if not added: return Outcome(Status.ALREADY)
    if ctx.options.dry_run:
        return Outcome(Status.DONE, f'Would add {len(added)} safety rules to {path}.')
    backup = path.with_name(path.name + '.legion-backup')
    if path.exists() and not backup.exists(): shutil.copy2(path, backup)
    write_json_atomic(path, merged)
    return Outcome(Status.DONE, f'Added {len(added)} safety rules to {path}.')


STEP = Step('floor', 'Add the safety floor',
            'These rules stop Claude from reading your secrets, wiping folders, force-pushing or loosening its own permissions.',
            True, step_floor)
