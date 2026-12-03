"""Check what Legion needs (git, python, node, claude) and that Python is new enough for the hooks."""
import platform, re
from pathlib import Path
from typing import Mapping

from .runner import Runner
from .steps import Context, Outcome, Status, Step

MIN_PYTHON = (3, 13)  # the floor the installer and hooks/run.sh accept
MIN_NODE = (24,)
BOOTSTRAP = 'Run install.ps1 (Windows) or install.sh (macOS, Linux, WSL2) from the Legion folder; it installs this for you.'
CLAUDE_HELP = ('Claude Code is not installed. ' + BOOTSTRAP +
               ' It uses the official installer from Anthropic; if that fails, run: npm install -g @anthropic-ai/claude-code'
               ' (more help: https://code.claude.com/docs/en/setup).')


def parse_version(text: str) -> tuple[int, ...] | None:
    m = re.search(r'\d+(\.\d+)*', text or '')
    return tuple(int(x) for x in m.group().split('.')) if m else None


def _version(run: Runner, argv: list[str], minimum: tuple[int, ...]) -> tuple[int, ...] | None:
    r = run.run(argv, timeout=30)
    v = parse_version(r.out + r.err) if r.code == 0 else None  # the Windows Store stub exits non-zero
    return v if v and v[:len(minimum)] >= minimum else None


def find_node(run: Runner) -> tuple[str, tuple[int, ...]] | None:
    """The Node 24+ to use: mise's own first, since an older Node installed for all users can come first on the
    PATH (Windows searches the system Path before the user's); else node on PATH."""
    # shortcut: mise which gives a versioned folder, so pruning old Node versions breaks MCP servers until the
    # installer reruns; switch to the mise shim path if that bites.
    r = run.run(['mise', 'which', 'node'], timeout=30)
    for exe in ([r.out.strip()] if r.code == 0 and r.out.strip() else []) + ['node']:
        v = _version(run, [exe, '--version'], MIN_NODE)
        if v: return exe, v
    return None


def find_python(run: Runner) -> tuple[str, tuple[int, ...]] | None:
    """The Python 3.13+ to use: mise's own first, since an older Python installed for all users can come first on
    the PATH (Windows searches the system Path before the user's); else python3, python, py on the PATH."""
    r = run.run(['mise', 'which', 'python'], timeout=30)
    for exe in ([r.out.strip()] if r.code == 0 and r.out.strip() else []) + ['python3', 'python', 'py']:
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
    need = {'git': 'Git', 'python': f'Python {_dotted(MIN_PYTHON)} or newer', 'node': f'Node {MIN_NODE[0]} or newer'}
    missing = [label for k, label in need.items() if not found[k]]
    if missing:
        return Outcome(Status.FAILED, f'missing: {", ".join(missing)}. {BOOTSTRAP}')
    if not found['claude']:
        return Outcome(Status.FAILED, CLAUDE_HELP)
    return Outcome(Status.ALREADY, 'Git, Python, Node and Claude Code are all in place.')


STEP = Step('prereqs', 'Check your computer', 'Legion needs Git, Python, Node and Claude Code; this only looks, it installs nothing.',
            True, step_prereqs)
