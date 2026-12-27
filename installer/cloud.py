"""solis cloud: the setup script for Claude Code cloud environments, with this computer's setup answers in it."""
from __future__ import annotations
import shlex

from . import profile

CARRIED = ('agent_name', 'user_name', 'address', 'plan', 'approvals')  # never lite, project, machine or onboarded
REQUIRED = ('agent_name', 'address', 'plan')
HEAD = ('Paste these lines into the "Setup script" box of your cloud environment '
        '(claude.ai/code, New, Environments):')
MISSING = ('Some setup answers are missing, so cloud sessions will still ask them. '
           'Run /solis:start on this computer first.')
PREPARE = ['rm -rf /tmp/legion',
           'git clone --depth 1 --branch main https://github.com/subhash1208/legion-solis /tmp/legion']


def _answers(data: dict) -> dict:
    """The carried answers that still pass the same check as solis profile set."""
    kept = {}
    for name in CARRIED:
        value = data.get(name)
        if not isinstance(value, str): continue
        try: kept[name] = profile.FIELDS[name](value)
        except ValueError: continue
    return kept


def lines(data: dict, security: str) -> list[str]:
    """Instructions first, then the script as the last lines, unindented so it can be copied."""
    kept = _answers(data)
    out = [HEAD]
    if not all(name in kept for name in REQUIRED): out.append(MISSING)
    parts = ['sh /tmp/legion/install.sh --cloud']
    for name, value in kept.items(): parts += ['--profile', shlex.quote(f'{name}={value}')]
    parts += ['--security', security]
    return [*out, '', *PREPARE, ' '.join(parts)]
