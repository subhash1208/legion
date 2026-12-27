"""Routing (spec 7.6): writes Solis's agents into <claude home>/agents as solis-<role>.md with the plan's model
and effort, and sets the main chat's model. Plugin agents are namespaced (solis:x) and cannot be overridden by name,
so the plugin ships templates only and these copies are the agents (verified 2026-12-03, see docs/hook-rules.md).
Safe to run at every session start: it writes only what differs."""
from __future__ import annotations
import copy, json, re
from pathlib import Path

from tools.routing import table

from .floor import FloorError, backup_once, read_settings, write_atomic, write_json_atomic

MARKER = '<!-- solis-routed'
LEGACY_MARKER = '<!-- legion-routed'  # agents written by Legion 0.8 and earlier; they are replaced by solis-*
PREFIX = 'solis-'
OLDER = ('This chat is still running an older Solis than the one installed, so I left Solis\'s helper agents as they are. '
         'Chats that are already open keep the old version. Type /reload-plugins in them, or start a new chat (on your phone, start a new chat).')


def _version(plugin_root: Path) -> str:
    try: return json.loads((plugin_root / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
    except (OSError, ValueError, KeyError): return 'unknown'


def _parse(v: str) -> tuple[int, ...] | None:
    try: return tuple(int(x) for x in v.split('.'))
    except ValueError: return None


def _newest_installed(agents_dir: Path) -> str | None:
    pairs = []
    for p in agents_dir.glob(PREFIX + '*.md'):
        try: text = p.read_text(encoding='utf-8', errors='replace')
        except OSError: continue
        m = re.search(re.escape(MARKER) + r'.*?version=([^\s;]+)', text)
        if not m: continue
        parsed = _parse(m.group(1))
        if parsed is not None: pairs.append((parsed, m.group(1)))
    return max(pairs)[1] if pairs else None


def render(text: str, role: str, routed: tuple[str, str] | None, plan: str, version: str) -> str:
    """The template with name set to solis-<role>, model and effort routed, and the marker line after the frontmatter."""
    m = re.match(r'---\n(.*?)\n---\n', text.replace('\r\n', '\n'), re.S)
    if not m: raise ValueError(f'agent template {role} has no frontmatter')
    fields = {'name': PREFIX + role, **({'model': routed[0], 'effort': routed[1]} if routed else {})}
    lines = m.group(1).split('\n')
    for key, value in fields.items():
        i = next((i for i, l in enumerate(lines) if l.startswith(key + ':')), None)
        if i is None: lines.append(f'{key}: {value}')
        else: lines[i] = f'{key}: {value}'
    marker = f'{MARKER} plan={plan} source={role} version={version}; rewritten at session start, edit the plugin -->\n'
    return '---\n' + '\n'.join(lines) + '\n---\n' + marker + text.replace('\r\n', '\n')[m.end():]


def _agents(plugin_root, agents_dir, plan, routes) -> list[str]:
    try: roles = json.loads((plugin_root / 'routing' / 'roles.json').read_text(encoding='utf-8'))
    except (OSError, ValueError): roles = {}
    lines, version, sources = [], _version(plugin_root), sorted((plugin_root / 'agent-templates').glob('*.md'))
    for src in sources:
        target = agents_dir / (PREFIX + src.stem + '.md')
        current = target.read_text(encoding='utf-8', errors='replace') if target.exists() else None
        if current is not None and MARKER not in current:
            lines.append(f'You have your own {target.stem} agent, so I left it as it is.')
            continue
        want = render(src.read_text(encoding='utf-8'), src.stem, routes.get(roles.get(src.stem, src.stem)), plan, version)
        if current != want:
            write_atomic(target, want, user_file=True)
    names = {PREFIX + s.stem for s in sources}
    for old in agents_dir.glob(PREFIX + '*.md'):
        if old.stem not in names and MARKER in old.read_text(encoding='utf-8', errors='replace'):
            old.unlink()
    for old in agents_dir.glob('legion-*.md'):  # Legion's copies, replaced above; a user's own legion-x.md has no mark
        if LEGACY_MARKER in old.read_text(encoding='utf-8', errors='replace'): old.unlink()
    return lines


def _main_model(claude_home, solis_home, record, main) -> tuple[list[str], dict]:
    path = claude_home / 'settings.json'
    try: settings = read_settings(path)
    except FloorError as exc: return [f'I could not set the main model: {exc}'], record
    model, effort = main
    out = copy.deepcopy(settings)
    current = out.get('model')
    lines = []
    if current not in (None, record.get('main_model'), model):
        lines.append(f'You picked {current} yourself as the main model, so I kept it.')
    else:
        # Drop the effort saved for the old main model, or uninstall later cannot find it.
        if record.get('main_model') != model:
            out, _ = unset_main_model(out, record)
            out = drop_main_effort(out, record)
        out['model'] = model
        per = out.setdefault('modelSettings', {})
        if isinstance(per, dict):
            entry = per.setdefault(model, {})
            if isinstance(entry, dict) and entry.get('effortLevel') in (None, record.get('main_effort')):
                entry['effortLevel'] = effort
        record = {**record, 'main_model': model, 'main_effort': effort}
    if out != settings:
        backup_once(solis_home, path)
        write_json_atomic(path, out, user_file=True)
    return lines, record


def solis_agents(agents_dir: Path) -> list[Path]:
    """Solis's agent files in agents_dir: solis-*.md and legion-*.md carrying a marker. A user's own file without one is not listed."""
    out = []
    for p in sorted([*agents_dir.glob(PREFIX + '*.md'), *agents_dir.glob('legion-*.md')]):
        try: text = p.read_text(encoding='utf-8', errors='replace')
        except OSError: continue
        if MARKER in text or LEGACY_MARKER in text: out.append(p)
    return out


def unset_main_model(settings: dict, record: dict) -> tuple[dict, bool]:
    """Settings without the main model and effort Solis set, if the user has not changed them. (settings, whether removed)"""
    out = copy.deepcopy(settings)
    model = record.get('main_model')
    if not isinstance(model, str) or out.get('model') != model: return out, False
    del out['model']
    return drop_main_effort(out, record), True


def drop_main_effort(settings: dict, record: dict) -> dict:
    """Settings without the effort Solis saved for the old main model, if the user has not changed it."""
    out = copy.deepcopy(settings)
    model = record.get('main_model')
    per = out.get('modelSettings')
    entry = per.get(model) if isinstance(model, str) and isinstance(per, dict) else None
    if isinstance(entry, dict) and 'effortLevel' in entry and entry['effortLevel'] == record.get('main_effort'):
        del entry['effortLevel']
        if not entry: del per[model]
        if not per: del out['modelSettings']
    return out


def apply(plugin_root: Path, claude_home: Path, solis_home: Path, plan: str | None) -> list[str]:
    """Plain-words lines for anything the user should know; [] when nothing needed saying or changing.
    A plan other than pro or max (or None) is unknown: agents use the Pro table and the main model is left alone."""
    known = plan in ('pro', 'max')
    plan = plan if known else 'pro'
    routes = table(plan)
    rec_path = solis_home / 'applied.json'
    try: record = json.loads(rec_path.read_text(encoding='utf-8'))
    except (OSError, ValueError): record = {}
    if not isinstance(record, dict): record = {}
    newest = _newest_installed(claude_home / 'agents') if (claude_home / 'agents').exists() else None
    n, m = (_parse(newest) if newest else None), _parse(_version(plugin_root))
    if n is not None and m is not None and n > m:
        # An old chat must not roll back agents a newer chat wrote; say it once per newest version.
        if record.get('older_said') == newest: return []
        write_json_atomic(rec_path, {**record, 'older_said': newest})
        return [OLDER]
    before = {p: p.read_bytes() for p in (claude_home / 'agents').glob(PREFIX + '*.md')} if (claude_home / 'agents').exists() else {}
    lines = _agents(plugin_root, claude_home / 'agents', plan, routes)
    main_lines, new_record = _main_model(claude_home, solis_home, record, routes['main']) if known else ([], record)
    new_record = {**new_record, 'version': _version(plugin_root), **({'plan': plan} if known else {})}
    after = {p: p.read_bytes() for p in (claude_home / 'agents').glob(PREFIX + '*.md')}
    changed = before != after or new_record.get('main_model') != record.get('main_model')
    kept = lines + main_lines
    new_record['said'] = kept  # "I kept yours" is said when it changes, not at every session start
    if new_record != record:
        write_json_atomic(rec_path, new_record)
    out = kept if kept != record.get('said') else []
    if changed:
        start = 'Solis refreshed its helper agents' if record.get('version') else 'Solis set up its helper agents'  # a record means Solis ran here before
        out.insert(0, f'{start} for your {plan.capitalize()} plan.' if known else f'{start}.')
    return out
