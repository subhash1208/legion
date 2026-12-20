"""Check what Legion needs (git, python, node, claude) and that Python is new enough for the hooks."""
from __future__ import annotations

import platform, re
from pathlib import Path
from typing import Mapping

from .runner import Runner
from .steps import Context, Outcome, Status, Step

# The version numbers live here only. Python 3.9+ works; the installer installs 3.14 when Python is missing or older than 3.9.
MIN_PYTHON = (3, 9)  # the floor the installer and hooks/run.sh accept
RECOMMENDED_PYTHON = (3, 14)
SUPPORTED_SINCE = (3, 11)  # older Pythons no longer get security fixes
MIN_NODE = (24,)
BOOTSTRAP = 'Run install.ps1 (Windows) or install.sh (macOS, Linux, WSL2) from the Legion folder; it installs this for you.'
CLAUDE_HELP = ('Claude Code is not installed. ' + BOOTSTRAP +
               ' It uses the official installer from Anthropic; if that fails, run: npm install -g @anthropic-ai/claude-code'
               ' (more help: https://code.claude.com/docs/en/setup).')

CLOUD_HELP = 'Cloud sessions include these, so check the setup script runs inside a Claude Code cloud environment.'
CLOUD_CLAUDE_HELP = 'Claude Code was not found on this cloud computer. ' + CLOUD_HELP


def parse_version(text: str) -> tuple[int, ...] | None:
    m = re.search(r'\d+(\.\d+)*', text or '')
    return tuple(int(x) for x in m.group().split('.')) if m else None


def _version(run: Runner, argv: list[str], minimum: tuple[int, ...]) -> tuple[int, ...] | None:
    r = run.run(argv, timeout=30)
    v = parse_version(r.out + r.err) if r.code == 0 else None  # the Windows Store stub exits non-zero
    return v if v and v[:len(minimum)] >= minimum else None


def _candidates(run: Runner, tool: str) -> list[str]:
    """The executables to try for tool: mise's own first, since an older one installed for all users can come first
    on the PATH (Windows searches the system Path before the user's); then the PATH names."""
    # shortcut: mise which gives a versioned folder, so pruning old Node versions breaks MCP servers until the
    # installer reruns; switch to the mise shim path if that bites.
    r = run.run(['mise', 'which', tool], timeout=30)
    first = [r.out.strip()] if r.code == 0 and r.out.strip() else []
    return first + {'python': ['python3', 'python', 'py'], 'node': ['node']}[tool]


def others_found(run: Runner, tool: str, chosen: tuple[int, ...] | None) -> list[tuple[int, ...]]:
    """The versions of tool on this computer other than chosen, each once, in candidate order."""
    found: list[tuple[int, ...]] = []
    for exe in _candidates(run, tool):
        v = _version(run, [exe, '--version'], ())
        if v and v != chosen and v not in found: found.append(v)
    return found


def find_node(run: Runner) -> tuple[str, tuple[int, ...]] | None:
    """The Node 24+ to use, from the candidates in order."""
    for exe in _candidates(run, 'node'):
        v = _version(run, [exe, '--version'], MIN_NODE)
        if v: return exe, v
    return None


def find_python(run: Runner) -> tuple[str, tuple[int, ...]] | None:
    """The Python 3.9+ to use, from the candidates in order."""
    for exe in _candidates(run, 'python'):
        v = _version(run, [exe, '--version'], MIN_PYTHON)
        if v: return exe, v
    return None


def check(run: Runner) -> dict[str, tuple[int, ...] | None]:
    return {'git': _version(run, ['git', '--version'], (1,)), 'python': (find_python(run) or (None, None))[1],
            'node': (find_node(run) or (None, None))[1],
            'claude': _version(run, ['claude', '--version'], (1,))}


def platform_kind(env: Mapping[str, str], proc_version: str | None = None, system: str | None = None) -> str:
    system = system or platform.system()
    if system == 'Windows': return 'windows'
    if system == 'Darwin': return 'macos'
    if proc_version is None:
        try: proc_version = Path('/proc/version').read_text(errors='replace')
        except OSError: proc_version = ''
    low = proc_version.lower()
    return 'wsl2' if ('microsoft' in low and 'wsl2' in low) or env.get('WSL_INTEROP') else 'linux'


def _dotted(v: tuple[int, ...]) -> str:
    return '.'.join(map(str, v))


def step_prereqs(ctx: Context) -> Outcome:
    found = check(ctx.run)
    need = {'git': 'Git', 'python': f'Python {_dotted(MIN_PYTHON)} or newer'}
    missing = [label for k, label in need.items() if not found[k]]
    if missing:
        return Outcome(Status.FAILED, f'missing: {", ".join(missing)}. {CLOUD_HELP if ctx.options.cloud else BOOTSTRAP}')
    if not found['claude']:
        return Outcome(Status.FAILED, CLOUD_CLAUDE_HELP if ctx.options.cloud else CLAUDE_HELP)
    py, node = found['python'], found['node']
    parts = [f'Git {_dotted(found["git"])}', f'Python {_dotted(py)} (Legion uses this one)']
    if node: parts.append(f'Node {_dotted(node)}')
    parts.append(f'Claude Code {_dotted(found["claude"])}')
    lines = ['In use: ' + ', '.join(parts) + '.']
    others = ([f'Python {_dotted(v)}' for v in others_found(ctx.run, 'python', py)] +
              [f'Node {_dotted(v)}' for v in others_found(ctx.run, 'node', node)])
    if others: lines.append('Also on this computer: ' + ', '.join(others) + '.')
    notes = []
    if found['python'][:2] < SUPPORTED_SINCE:  # a note only: nothing is installed and nobody is asked
        xy = _dotted(found['python'][:2])
        notes.append(f'Your Python {xy} works with Legion. Python {_dotted(RECOMMENDED_PYTHON)} is recommended, '
                     f'because {xy} no longer gets security fixes.')
    if not node:
        notes.append(f'Node.js {MIN_NODE[0]} or newer was not found; it is optional (only two extra helpers need it).')
    return Outcome(Status.ALREADY, ' '.join(lines + notes))


STEP = Step('prereqs', 'Check your computer', 'Legion needs Git, Python and Claude Code (Node is optional: without it the memory and thinking helpers are skipped); this only looks, it installs nothing.',
            True, step_prereqs)
