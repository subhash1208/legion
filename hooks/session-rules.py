#!/usr/bin/env python3
"""SessionStart hook: injects the Legion core rules (a plugin cannot ship CLAUDE.md), the user's onboarding answers
(name, how to address them, lite mode) and a nudge to run /legion:start when there are none, and keeps Legion's
routed agents in step with the plugin and the plan. Always exits 0."""
from __future__ import annotations
import json, os, sys
from pathlib import Path

from _hooklib import add_context

ROOT = Path(__file__).resolve().parents[1]
NUDGE = 'Legion is not set up yet. When the user is ready, run the `/legion:start` skill (a short first-time setup).'
LEGION_BASH = 'Run `legion` commands with the Bash tool.'
BAD = ('The Legion profile could not be read. Offer to run `/legion:start` again, or `legion profile set ...` to '
       'rewrite it.')
PLUGIN_ONLY = ('Only the Legion plugin is installed. The full setup adds safety rules to Claude\'s settings, a security mode '
               'and the legion command in the user\'s own terminal. To add it, they run this in their own terminal: ')
CLOUD = ("Legion's answers are not saved in this cloud session, so work with the defaults and do not offer `/legion:start` "
         '(its answers would be lost when the session ends). If the user asks how to set it up, point them to docs/cloud.md '
         'in the Legion repository: a setup script for their cloud environment.')


def installer_cmd() -> str:
    """The command that runs this copy's installer, for the user's own terminal."""
    script = 'install.ps1' if os.name == 'nt' else 'install.sh'
    return f'powershell -ExecutionPolicy Bypass -File "{ROOT / script}"' if os.name == 'nt' else f'sh "{ROOT / script}"'


def no_profile_context() -> list[str]:
    """The first-run lines when there is no profile: cloud sessions get no nudge, plugin-only installs get the full-setup hint."""
    if os.environ.get('CLAUDE_CODE_REMOTE') == 'true':
        return [CLOUD]
    from installer import command
    if command.legion_scripts(os.environ):
        return [NUDGE]
    return [NUDGE, CHECK + PLUGIN_ONLY + installer_cmd() + '.']


def launcher_env(env) -> bool:
    """Keep the `legion` function current in CLAUDE_ENV_FILE. The file is only appended to: other plugins write there too.
    True when Claude needs the function and the file is set, so the Bash hint is given only with a function."""
    sys.path.insert(0, str(ROOT))
    import shutil
    from installer import command
    own, unset = "legion() { sh '", "unset -f legion"  # Legion's lines; a later one wins, so an old function is unset
    shims = command.legion_scripts(env)
    if shims and shutil.which('legion', path=env.get('PATH')):
        want = None  # the installer's command is on PATH: Claude finds it without a function
    elif shims:
        want = next((p for p in shims if p.name == 'legion'), None)  # the installer's sh shim
    else:
        want = ROOT / 'launcher' / 'legion'  # plugin only
    line = f'legion() {{ sh {command.sh_quote(want.as_posix())} "$@"; }}' if want else None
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
    from installer.paths import claude_home, legion_home
    home = legion_home(os.environ)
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
        lines = [f'Legion could not update its agents: {exc}']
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
    """The line for a Legion command copy older than the plugin. From 0.1.3 the copy knows `legion update`; older ones get the installer command."""
    current = version_tuple(copy)
    if current and current >= (0, 1, 3):
        ask = 'they can ask you to update Legion, or ' if current >= (0, 8, 0) else ''  # older copies refuse inside Claude
        return ('Legion was updated, but its legion command still runs the old version. Tell the user once, in plain words: '
                f'to finish the update, {ask}run legion update in their own terminal.')
    return ('Legion was updated, but its legion command still runs the old version. Tell the user once, in plain words: '
            'to finish the update, run this in their own terminal: ' + installer_cmd())


def update_context() -> list[str]:
    """Lines on a newer Legion, missing helper plugins, and a Legion command copy older than the plugin (`claude plugin update` refreshes only the plugin)."""
    sys.path.insert(0, str(ROOT))
    from installer import companions, update_check
    from installer.paths import claude_home, legion_home
    out = [CHECK + line for line in update_check.check(ROOT, legion_home(os.environ), os.environ)
           + companions.check(ROOT, claude_home(os.environ), legion_home(os.environ))]
    if not (legion_home(os.environ) / 'app').is_dir():
        return out
    plugin = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
    try:
        copy = (legion_home(os.environ) / 'app' / 'VERSION').read_text(encoding='utf-8').strip()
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
        return ["Legion's run file could not be read; run legion run status."]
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
    line = f"A Legion run is in progress here: {run['work_type']}, {stage} ({done}/{len(run['stages'])}), {words}."
    if run['status'] == 'waiting' and run['waiting_for'] and not helper:
        line += f" The question: {run['waiting_for']}"
    step = 'continue' if run['status'] in ('waiting', 'stuck') else 'next'
    return [line + f' When the user says continue, run `legion run {step}` and carry on with the /legion:run skill.']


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
        text += ''.join('\n' + part + '\n' for part in run_context(source))
except Exception as exc:  # the run line is a bonus; the rules above must survive
    sys.stderr.write(f"[session-rules] {exc}\n")
legion_needed = False
try:
    legion_needed = launcher_env(os.environ)
except Exception as exc:  # the legion command is a bonus; the rules must survive
    sys.stderr.write(f"[session-rules] {exc}\n")
if text and legion_needed:
    text += '\n' + LEGION_BASH + '\n'
try:
    sys.path.insert(0, str(ROOT))
    import datetime
    from installer import projects
    from installer.paths import legion_home
    projects.record(legion_home(os.environ), os.environ.get('CLAUDE_PROJECT_DIR') or os.getcwd(), datetime.date.today().isoformat())
except Exception:  # noting the folder is a bonus; it must never stop a chat
    pass
if text:
    add_context("SessionStart", text)
sys.exit(0)
