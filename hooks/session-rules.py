#!/usr/bin/env python3
"""SessionStart hook: injects the Legion core rules (a plugin cannot ship CLAUDE.md), the user's onboarding answers
(name, how to address them, lite mode) and a nudge to run /legion:start when there are none, and keeps Legion's
routed agents in step with the plugin and the plan. Always exits 0."""
import os, sys
from pathlib import Path

from _hooklib import add_context

ROOT = Path(__file__).resolve().parents[1]
NUDGE = 'Legion is not set up yet. When the user is ready, run the `/legion:start` skill (a short first-time setup).'
BAD = ('The Legion profile could not be read. Offer to run `/legion:start` again, or `legion profile set ...` to '
       'rewrite it.')


def profile_context() -> list[str]:
    sys.path.insert(0, str(ROOT))
    from installer import profile, routing_apply
    from installer.paths import claude_home, legion_home
    home = legion_home(os.environ)
    data = profile.read(home)
    out = []
    if data is None:
        out.append(BAD if profile.path(home).exists() else NUDGE)
    else:
        if data.get('agent_name') and data.get('address'):
            user = f" The user's name is {data['user_name']}." if data.get('user_name') else ''
            out.append(f"Your name is {data['agent_name']}.{user} Call the user {data['address']}.")
        if data.get('lite'):
            out.append((ROOT / 'rules' / 'lite.md').read_text(encoding='utf-8').strip())
    plan = (data or {}).get('plan') or 'pro'
    if plan not in ('pro', 'max'):  # hand-edited: keep the name lines, say it plainly, use the lighter table
        out.append(BAD)
        plan = 'pro'
    try:
        lines = routing_apply.apply(ROOT, claude_home(os.environ), home, plan)
    except Exception as exc:  # the identity lines above must survive a routing failure
        lines = [f'Legion could not update its agents: {exc}']
    if lines:
        out.append('Tell the user in one short sentence: ' + ' '.join(lines))
    return out


text = ''
try:
    text = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')
    text += ''.join('\n' + part + '\n' for part in profile_context())
except Exception as exc:  # a broken install must not stop the session from starting
    sys.stderr.write(f"[session-rules] {exc}\n")
if text:
    add_context("SessionStart", text)
sys.exit(0)
