"""solis uninstall: lists what Solis installed, asks about each part, then removes it in a fixed order.

Only what Solis can show it installed is removed. The record (installed.json) says what the installer added; without
one, Solis's own markers say what is Solis's."""
from __future__ import annotations
import json, shutil
from pathlib import Path

from . import floor, marketplace, plugins, projects, receipt, routing_apply, security
from .claude_cli import ClaudeCli
from .solis_cli import from_claude
from .mcp import load_servers
from .paths import claude_home, solis_home
from .runner import Runner
from .uninstall_local import Part, _is_solis_home, home_part, path_part, solis_folders
from .uninstall_tools import describe, homebrew_left, run_tool, tools

OLD_RULES = ['Edit(~/.legion/security.json)', 'Edit(~/.legion/python)']  # the safety rules Legion 0.8 wrote into settings.json

REFUSE = f"Run solis uninstall in your own terminal, not inside Claude: it removes Solis's safety rules. {security.REMOTE}"
HEAD = 'Solis will remove what it installed. Your project run files stay.'
NOTHING = 'Solis is not installed here: nothing to remove.'
ASK_TOOLS = 'Keep them, or remove them too? [keep/remove] '
CONFIRM = 'Type yes to remove these: '
CLOSE = ("Close every Claude Code window first: an open one keeps Solis's helper tools running and its folder "
         'cannot be deleted.')
LEFT = 'Left alone: {} (you had it before Solis, or Solis cannot tell).'
LEFT_HINT = 'To remove one yourself: claude plugin uninstall <name>, or claude mcp remove <name> -s user for a helper tool.'


def _fold(value) -> str:
    return str(value).replace('\\', '/').casefold()


def _applied(home: Path) -> dict:
    try: data = json.loads((home / 'applied.json').read_text(encoding='utf-8'))
    except (OSError, ValueError): return {}
    return data if isinstance(data, dict) else {}


def _plugins(cli: ClaudeCli, rec: dict) -> tuple[Part | None, list[str]]:
    installed, recorded = cli.plugin_ids(), set(rec.get('plugins') or [])
    ours = sorted((p for p in installed if p.endswith('@legion') or p in recorded), key=lambda p: (p != 'solis@legion', p))  # its helpers follow it; before 0.7.0 they were its dependencies
    left = [LEFT.format(pid.rsplit('@', 1)[0]) for pid in [*plugins.DATA['mandatory'], *plugins.DATA['optional'].values()]
            if pid in installed and pid not in recorded and not pid.endswith('@legion')]
    users = {p.rsplit('@', 1)[-1] for p in installed if p not in ours}
    have = cli.marketplace_names()
    markets = sorted(m for m in {'legion', *rec.get('marketplaces', [])} if m in have and (m == 'legion' or m not in users))
    if not ours and not markets: return None, left
    bits = [f'{len(ours)} plugin{"s" if len(ours) != 1 else ""}'] if ours else []
    bits += [f'the {m} marketplace' for m in markets]
    label = f'The Solis plugin and its helpers ({", ".join(bits)})'

    def remove() -> list[str]:
        out, failed = [], set()
        for pid in ours:
            r = cli.plugin_uninstall(pid)
            # Claude Code can have renamed the old plugin away on its own update since the list was read
            if r.code == 0 or 'not found in installed plugins' in f'{r.err}\n{r.out}': out.append(f'Removed: plugin {pid}.')
            else:
                failed.add(pid)
                out.append(f'Could not: remove plugin {pid}. Run: claude plugin uninstall {pid} --scope user')
        busy = {p.rsplit('@', 1)[-1] for p in failed}
        for m in markets:
            if m in busy: out.append(f'Left: marketplace {m} (a plugin from it could not be removed).')
            elif cli.marketplace_remove(m).code == 0: out.append(f'Removed: marketplace {m}.')
            else: out.append(f'Could not: remove marketplace {m}. Run: claude plugin marketplace remove {m}')
        return out
    return Part('plugins', label, remove), left


def _mcp(cli: ClaudeCli, rec: dict, homes: list[Path]) -> tuple[Part | None, list[str]]:
    needles, recorded = [_fold(h).rstrip('/') + '/' for h in homes], set(rec.get('mcp') or [])  # a path boundary: not <home>-old/
    ours, left = [], []
    for name in load_servers():
        text = cli.mcp_details(name)  # '' when it is not registered
        if not text: continue
        if any(n in _fold(text) for n in needles): ours.append(name)  # the command it runs is inside a Solis folder
        elif name not in recorded: left.append(LEFT.format(name))
    ours += [n for n in sorted(recorded) if n not in ours and cli.mcp_exists(n)]
    if not ours: return None, left
    label = 'The memory and thinking helper tools (and what Claude remembers through them)'

    def remove() -> list[str]:
        out = []
        for name in ours:
            if cli.mcp_remove(name).code == 0: out.append(f'Removed: helper tool {name}.')
            else: out.append(f'Could not: remove helper tool {name}. Run: claude mcp remove {name} --scope user')
        return out
    return Part('mcp', label, remove), left


def _edit_settings(path: Path, env, rec: dict | None) -> tuple[dict, list[str]]:
    """Claude's settings without Solis's parts, and the names of what came out. Raises on an unreadable file."""
    r = rec or {}
    # The safety floor and helper setting come from the full installer only (it pins the hooks' Python); a
    # plugin-only person's own matching rules stay.
    full = ((solis_home(env) / 'python').exists() or (solis_home(env) / 'app').exists()
            or bool(r.get('floor_rules') or r.get('fork_env')))  # only the full installer writes these
    rules = list(dict.fromkeys([*floor.floor_rules(), *OLD_RULES, *floor.custom_rules(env), *(r.get('floor_rules') or [])])) if full else []
    before = r.get('security') if isinstance(r.get('security'), dict) else {}
    out, rules_gone = floor.unmerge_floor(floor.read_settings(path), rules)
    out, fork = floor.unmerge_fork(out, bool(r.get('fork_env'))) if full else (out, False)
    out, auto = marketplace.without_entry(out)
    out, sec = security.restore(out, before)
    out, model = routing_apply.unset_main_model(out, _applied(solis_home(env)))
    names = [n for n, hit in (('safety rules', rules_gone), ('helper setting', fork), ('automatic updates', auto),
                              ('security settings', sec), ('main model', model)) if hit]
    return out, names


def _backups(env, rec: dict | None) -> list[Path]:
    """Settings copies Solis made (*.solis-backup, or Legion's *.legion-backup): those in the record and the ones it always writes."""
    suffixes = (floor.SOLIS_BACKUP, floor.OLD_BACKUP)
    found = [Path(p) for p in (rec or {}).get('backup') or []]
    for suffix in suffixes:
        found.append(claude_home(env) / ('settings.json' + suffix))
        found += [Path(e['path']) / '.claude' / ('settings.local.json' + suffix) for e in projects.load(solis_home(env)).values()]
    return [p for p in dict.fromkeys(found) if p.name.endswith(suffixes) and p.is_file()]


def _drop(paths: list[Path]) -> list[str]:
    out = []
    for p in paths:
        try: p.unlink(); out.append(f'Removed: {p}.')
        except OSError: out.append(f'Could not: remove {p} (delete it by hand).')
    return out


def _settings(env, rec: dict | None, state: dict) -> Part | None:
    path = claude_home(env) / 'settings.json'
    try: names, bad = _edit_settings(path, env, rec)[1], False
    except (floor.FloorError, OSError, UnicodeDecodeError): names, bad = [], True  # listed, so the walk reports it
    if not (names or bad or _backups(env, rec)): return None

    def remove() -> list[str]:
        try:
            new, changed = _edit_settings(path, env, rec)
            if changed: floor.write_json_atomic(path, new, user_file=True)
        except (floor.FloorError, OSError, UnicodeDecodeError) as e:
            state['settings_failed'] = True
            return [f'Could not: change your Claude settings ({e}). The Solis folder is kept so a second run can finish.']
        lines = [f"Removed: Solis's changes to your Claude settings ({', '.join(changed)})."] if changed else []
        return lines + _drop(_backups(env, rec))
    return Part('settings', "Solis's changes to your Claude settings (safety rules, security mode, main model)", remove)


def _agents(chome: Path) -> Part | None:
    files = routing_apply.solis_agents(chome / 'agents')
    if not files: return None

    def remove() -> list[str]:
        out, gone = [], 0
        for p in files:
            try: p.unlink(); gone += 1
            except OSError: out.append(f'Could not: remove {p} (delete it by hand).')
        return ([f'Removed: {gone} Solis agent file(s).'] if gone else []) + out
    return Part('agents', f"Solis's agent files ({len(files)})", remove)


def _project_security(folder: Path, before: dict) -> list[str]:
    path = folder / '.claude' / 'settings.local.json'
    try:
        new, changed = security.restore(floor.read_settings(path), before)
        if changed: floor.write_json_atomic(path, new)
    except (floor.FloorError, OSError, UnicodeDecodeError) as e:
        return [f'Could not: put back the security settings in {path} ({e}).']
    return [f"Removed: the security settings Solis set in {path} ({', '.join(changed)})."] if changed else []


def _projects(home: Path, rec: dict | None) -> Part | None:
    recorded = (rec or {}).get('project_security') or {}
    jobs = []
    for key, entry in projects.load(home).items():
        folder = Path(entry['path'])
        if not folder.is_dir(): continue
        skills, before = projects.solis_skills(folder), recorded.get(key)
        before = before if isinstance(before, dict) else {}
        if skills or before: jobs.append((folder, skills, before))
    if not jobs: return None
    label = f'Project skills Solis wrote (in {len(jobs)} project{"s" if len(jobs) != 1 else ""})'

    def remove() -> list[str]:
        out = []
        for folder, skills, before in jobs:
            for s in skills:
                try: shutil.rmtree(s); out.append(f'Removed: {s}.')
                except OSError: out.append(f'Could not: remove {s} (delete it by hand).')
            if before: out += _project_security(folder, before)
        return out
    return Part('projects', label, remove)


def build(env, run: Runner) -> tuple[list[Part], list[str]]:
    """The parts that have something to remove, in removal order, and the "Left alone" lines."""
    home, rec = solis_home(env), receipt.read(solis_home(env))
    cli, state, r = ClaudeCli(run), {'settings_failed': False}, rec or {}
    plugin_part, left = _plugins(cli, r)
    mcp_part, mcp_left = _mcp(cli, r, solis_folders(env))
    if home.is_dir() and not _is_solis_home(home):
        mcp_left.append(f"Left alone: {home} (Solis cannot tell that everything in it is Solis's).")
    found = [plugin_part, mcp_part, _settings(env, rec, state), _agents(claude_home(env)),
             _projects(home, rec), path_part(rec), home_part(env, state)]
    return [p for p in found if p], [*left, *mcp_left]


def _yes(answer: str) -> bool:
    return answer.strip().lower() in ('y', 'yes')


def _emit(lines: list[str]) -> bool:
    """Print result lines; True when one says something could not be removed."""
    for line in lines: print(line)
    return any(line.startswith('Could not') for line in lines)


def uninstall(env, stdin, *, all_: bool, dry_run: bool, run: Runner, ask, confirm, call) -> int:
    """Show the parts, ask about each (unless all_), then remove. 0 when nothing failed, else 1."""
    if from_claude(env, stdin):
        print(REFUSE)
        return 1
    rec = receipt.read(solis_home(env))
    parts, left = build(env, run)
    tool_list = tools(rec, env)
    brew = homebrew_left(rec)
    if not parts and not tool_list and not brew:
        print(NOTHING)
        return 0
    names = ', '.join(n for n, _ in tool_list)
    labels = [p.label for p in parts] + ([f'The tools the setup installed ({names})'] if tool_list else [])
    print(HEAD)
    print()
    for n, label in enumerate(labels, 1): print(f'  {n}. {label}')
    if brew or left:
        print()
        for line in brew + left: print(line)
        if left: print(LEFT_HINT)
    print()
    print(CLOSE)
    if dry_run:
        print('Dry run: nothing was changed.')
        return 0
    chosen = parts if all_ else [p for p in parts if _yes(ask(f'Remove {p.label}? [y/N] '))]
    use_tools = False
    if tool_list:
        print(f'Tools the setup installed: {names}.')
        use_tools = ask(ASK_TOOLS).strip().lower() == 'remove'
        if not use_tools:
            print('They stay. To remove one later:')
            for name, value in tool_list:
                print(f'  {name}:')
                for line in describe(value): print(f'    {line}')
    if not chosen and not use_tools:
        print('Nothing was changed.')
        return 0
    print()
    print('These will be removed:')
    for p in chosen: print(f'  - {p.label}')
    if use_tools: print(f'  - The tools the setup installed ({names})')
    print('Everything else stays.')
    if not confirm(CONFIRM):
        print('Nothing was changed.')
        return 1
    failed = commands_gone = False
    for p in chosen:
        if p.key == 'path': continue
        lines = p.remove()
        failed = _emit(lines) or failed
        if p.key == 'home':  # a command file that could not be deleted still needs its folder
            commands_gone = (any(line.startswith('Removed: ') and "Solis's folder" not in line for line in lines)
                             and not any(line.startswith('Could not: remove') for line in lines))
    done = {}  # tool name -> its result lines, for the tools that ran
    try:
        if use_tools:
            for name, value in tool_list:
                done[name] = run_tool(name, value, call)
                failed = _emit(done[name]) or failed
    finally:
        # the PATH part runs last even after Ctrl+C: mise's shims count as gone only when mise itself was removed
        mise = [line for name in ('mise', 'Node 26 and Python 3.14') for line in done.get(name, [])]
        mise_gone = 'mise' in done and not any('by hand' in line for line in mise)  # failed, or Solis cannot remove it
        for p in chosen:
            if p.key == 'path': failed = _emit(p.remove(mise_gone, commands_gone)) or failed
    return 1 if failed else 0
