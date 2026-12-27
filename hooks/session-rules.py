#!/usr/bin/env python3
"""SessionStart hook: injects the Solis core rules (a plugin cannot ship CLAUDE.md), the user's onboarding answers
(name, how to address them, lite mode) and a nudge to run /solis:start when there are none, and keeps Solis's
routed agents in step with the plugin and the plan. Always exits 0."""
from __future__ import annotations
import json, os, sys
from pathlib import Path

from _hooklib import add_context

ROOT = Path(__file__).resolve().parents[1]
NUDGE = 'Solis is not set up yet. When the user is ready, run the `/solis:start` skill (a short first-time setup).'
SOLIS_BASH = 'Run `solis` commands with the Bash tool.'
BAD = ('The Solis profile could not be read. Offer to run `/solis:start` again, or `solis profile set ...` to '
       'rewrite it.')
PLUGIN_ONLY = ('Only the Solis plugin is installed. The full setup adds safety rules to Claude\'s settings, a security mode '
               'and the solis command in the user\'s own terminal. To add it, they run this in their own terminal: ')
CLOUD = ("Solis's answers are not saved in this cloud session, so work with the defaults and do not offer `/solis:start` "
         '(its answers would be lost when the session ends). If the user asks how to set it up, point them to docs/cloud.md '
         'in the Solis repository: a setup script for their cloud environment.')


def installer_cmd() -> str:
    """The command that runs this copy's installer, for the user's own terminal."""
    script = 'install.ps1' if os.name == 'nt' else 'install.sh'
    return f'powershell -ExecutionPolicy Bypass -File "{ROOT / script}"' if os.name == 'nt' else f'sh "{ROOT / script}"'


def no_profile_context() -> list[str]:
    """The first-run lines when there is no profile: cloud sessions get no nudge, plugin-only installs get the full-setup hint."""
    if os.environ.get('CLAUDE_CODE_REMOTE') == 'true':
        return [CLOUD]
    from installer import command
    if command.solis_scripts(os.environ):
        return [NUDGE]
    return [NUDGE, CHECK + PLUGIN_ONLY + installer_cmd() + '.']


def launcher_env(env) -> bool:
    """Keep the `solis` function current in CLAUDE_ENV_FILE. The file is only appended to: other plugins write there too.
    True when Claude needs the function and the file is set, so the Bash hint is given only with a function."""
    sys.path.insert(0, str(ROOT))
    import shutil
    from installer import command
    own, unset = "solis() { sh '", "unset -f solis"  # Solis's lines; a later one wins, so an old function is unset
    solis = next((p for p in command.solis_scripts(env) if p.name == 'solis'), None)  # the installer's sh shim
    if solis and shutil.which('solis', path=env.get('PATH')):
        want = None  # the installer's command is on PATH: Claude finds it without a function
    elif solis:
        want = solis
    else:
        want = ROOT / 'launcher' / 'solis'  # plugin only, or an old install that has only the legion shim
    line = f'solis() {{ sh {command.sh_quote(want.as_posix())} "$@"; }}' if want else None
    target = env.get('CLAUDE_ENV_FILE')
    if not target:
        return False
    path = Path(target)
    text = path.read_bytes().decode('utf-8') if path.exists() else ''  # SessionStart also runs on resume, clear and compact
    ours = [ln.rstrip('\r') for ln in text.split('\n') if ln.startswith(own) or ln.rstrip('\r') == unset]
    last = ours[-1] if ours else None
    wanted = line or (unset if last not in (None, unset) else None)  # no function needed: unset an old one, once
    if wanted and last != wanted:
        with path.open('ab') as f:  # one LF line at the end, after a newline if the file lacks one
            f.write((b'\n' if text and not text.endswith('\n') else b'') + wanted.encode('utf-8') + b'\n')
    return line is not None


def profile_context() -> list[str]:
    sys.path.insert(0, str(ROOT))
    from installer import profile, routing_apply
    from installer.paths import claude_home, solis_home
    home = solis_home(os.environ)
    data = profile.read(home)
    out = []
    if data is None:
        out += [BAD] if profile.path(home).exists() else no_profile_context()
    else:
        if data.get('agent_name') and data.get('address'):
            user = f" The user's name is {data['user_name']}." if data.get('user_name') else ''
            out.append(f"Your name is {data['agent_name']}.{user} Call the user {data['address']}.")
        if data.get('lite'):
            out.append((ROOT / 'rules' / 'lite.md').read_text(encoding='utf-8').strip())
    plan = (data or {}).get('plan') or None  # None: no plan chosen yet, so the main model stays as it is
    if plan and plan not in ('pro', 'max'):  # hand-edited: keep the name lines and say it plainly
        out.append(BAD)
        plan = None
    try:
        lines = routing_apply.apply(ROOT, claude_home(os.environ), home, plan)
    except Exception as exc:  # the identity lines above must survive a routing failure
        lines = [f'Solis could not update its agents: {exc}']
    if lines:
        out.append('Tell the user in one short sentence: ' + ' '.join(lines))
    return out


CHECK = 'Tell the user once, in plain words: '


def version_tuple(text: str | None) -> tuple[int, ...] | None:
    """The version as a tuple of ints, or None when it does not parse."""
    try:
        return tuple(int(part) for part in text.split('.'))
    except (AttributeError, ValueError):
        return None


def updated_line(copy: str | None) -> str:
    """The line for a Solis command copy older than the plugin. From 0.9.0 the copy knows `solis update`; older ones get the installer."""
    current = version_tuple(copy)
    if current and current >= (0, 9, 0):
        return ('Solis was updated, but its solis command still runs the old version. Tell the user once, in plain words: '
                'to finish the update, they can ask you to update Solis, or run solis update in their own terminal.')
    return ('Legion was updated to Solis, but the move is not finished yet. Tell the user once, in plain words: '
            'to finish the update, run this in their own terminal: ' + installer_cmd())


def update_context() -> list[str]:
    """Lines on a newer Solis, missing helper plugins, and a Solis command copy older than the plugin (`claude plugin update` refreshes only the plugin)."""
    sys.path.insert(0, str(ROOT))
    from installer import companions, update_check
    from installer.paths import claude_home, solis_home
    out = [CHECK + line for line in update_check.check(ROOT, solis_home(os.environ), os.environ)
           + companions.check(ROOT, claude_home(os.environ), solis_home(os.environ))]
    if not (solis_home(os.environ) / 'app').is_dir():
        return out
    plugin = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
    try:
        copy = (solis_home(os.environ) / 'app' / 'VERSION').read_text(encoding='utf-8').strip()
    except OSError:  # a copy from before VERSION existed counts as older
        copy = None
    return ([updated_line(copy)] if copy != plugin else []) + out


def run_context(source) -> list[str]:
    from engine import state
    from engine.run_cli import HELPER_WAIT
    project = os.environ.get('CLAUDE_PROJECT_DIR') or os.getcwd()
    try:
        run = state.load(project)
    except state.StateError:
        return ["Solis's run file could not be read; run solis run status."]
    if not run or run['status'] not in ('running', 'waiting', 'paused', 'stuck'):
        return []
    if run['status'] == 'running' and source in ('startup', 'clear'):  # a new chat: the user decides when work goes on
        run.update(status='paused', paused={'reason': 'new_session', 'at': state.now()})
        state.save(project, run)
    done = sum(s['status'] in ('done', 'skipped') for s in run['stages'])
    helper = run['status'] == 'waiting' and run['waiting_for'] == HELPER_WAIT  # a helper agent is working, not the user
    words = {'running': 'running', 'waiting': 'waiting for a helper agent to report' if helper else 'waiting for the user',
             'paused': 'paused (usage limit or a break)', 'stuck': 'stuck (no progress after 3 tries)'}[run['status']]
    stage = f"stage {run['current']}" if run['current'] else 'between stages'
    line = f"A Solis run is in progress here: {run['work_type']}, {stage} ({done}/{len(run['stages'])}), {words}."
    if run['status'] == 'waiting' and run['waiting_for'] and not helper:
        line += f" The question: {run['waiting_for']}"
    step = 'continue' if run['status'] in ('waiting', 'stuck') else 'next'
    return [line + f' When the user says continue, run `solis run {step}` and carry on with the /solis:run skill.']


OLD_FOLDER = ('This project still uses the old folder name for now: read every .solis/ path as .legion/.')
BOTH = ('This project has both a .solis and an old .legion folder. Solis uses {name}. '
        'Move what you still need into it and delete the other.')


def folder_context(source) -> list[str]:
    """Renames an old .legion folder (not on compact) and says so; a project still on .legion keeps its old paths."""
    sys.path.insert(0, str(ROOT))
    from engine import move_project, state
    project = os.environ.get('CLAUDE_PROJECT_DIR') or os.getcwd()
    line = move_project.move(project, os.environ) if source != 'compact' else ''
    out = [CHECK + line] if line else []
    name = state.folder_name(project)
    if state.both_folders(project):
        out.append(CHECK + BOTH.format(name=name))
    if name == state.OLD:
        out.append(OLD_FOLDER)
    return out


try:
    payload = json.loads(sys.stdin.buffer.read().decode('utf-8'))
except Exception:
    payload = None
source = payload.get('source') if isinstance(payload, dict) and payload.get('source') else 'startup'
text = ''
try:
    text = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')
    text += ''.join('\n' + part + '\n' for part in profile_context() + update_context())
except Exception as exc:  # a broken install must not stop the session from starting
    sys.stderr.write(f"[session-rules] {exc}\n")
try:
    if text:
        text += ''.join('\n' + part + '\n' for part in folder_context(source))
except Exception as exc:  # the folder rename is a bonus; the rules above must survive
    sys.stderr.write(f"[session-rules] {exc}\n")
try:
    if text:
        text += ''.join('\n' + part + '\n' for part in run_context(source))
except Exception as exc:  # the run line is a bonus; the rules above must survive
    sys.stderr.write(f"[session-rules] {exc}\n")
solis_needed = False
try:
    solis_needed = launcher_env(os.environ)
except Exception as exc:  # the solis command is a bonus; the rules must survive
    sys.stderr.write(f"[session-rules] {exc}\n")
if text and solis_needed:
    text += '\n' + SOLIS_BASH + '\n'
try:
    sys.path.insert(0, str(ROOT))
    import datetime
    from installer import projects
    from installer.paths import solis_home
    projects.record(solis_home(os.environ), os.environ.get('CLAUDE_PROJECT_DIR') or os.getcwd(), datetime.date.today().isoformat())
except Exception:  # noting the folder is a bonus; it must never stop a chat
    pass
if text:
    add_context("SessionStart", text)
sys.exit(0)
