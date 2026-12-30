"""The setup script's own tools (Git, mise, its Node and Python, Claude Code): what removes each one, as commands or files."""
from __future__ import annotations
import os, shutil, sys
from pathlib import Path
from typing import Mapping

# The commands match how install.ps1 and install.sh installed each tool (the value written in installed.json).
GIT = {'winget': ['winget', 'uninstall', '--id', 'Git.Git', '-e'], 'brew': ['brew', 'uninstall', 'git'],
       'apt-get': ['sudo', 'apt-get', 'remove', '-y', 'git'], 'dnf': ['sudo', 'dnf', 'remove', '-y', 'git'],
       'pacman': ['sudo', 'pacman', '-R', '--noconfirm', 'git'], 'zypper': ['sudo', 'zypper', 'remove', '-y', 'git']}
MISE = {'winget': ['winget', 'uninstall', '--id', 'jdx.mise', '-e'], 'brew': ['brew', 'uninstall', 'mise'],
        'apt': ['sudo', 'apt', 'remove', '-y', 'mise'], 'dnf': ['sudo', 'dnf', 'remove', '-y', 'mise'],
        'script': ['mise', 'implode']}
MISE_TOOLS = ['mise', 'unuse', '-g', 'node@26', 'python@3.14']
CLAUDE_NPM = ['npm', 'uninstall', '-g', '@anthropic-ai/claude-code']
# Homebrew is shared with other programs, so Solis only points at its own uninstall help.
HOMEBREW_LEFT = ('Other programs may use it, so Solis leaves it. To remove it yourself, see '
                 'https://github.com/Homebrew/install#uninstall-homebrew')


def _claude_files() -> list[Path]:
    exe = 'claude.exe' if os.name == 'nt' else 'claude'
    return [Path.home() / '.local' / 'bin' / exe, Path.home() / '.local' / 'share' / 'claude']


def _mise_roots(env: Mapping[str, str]) -> list[Path]:
    """Folders mise keeps its tools in; a superset is safe, it only makes more commands shown instead of run."""
    roots = [env.get('MISE_DATA_DIR'), env.get('XDG_DATA_HOME') and Path(env['XDG_DATA_HOME']) / 'mise',
             env.get('LOCALAPPDATA') and Path(env['LOCALAPPDATA']) / 'mise', Path.home() / '.local' / 'share' / 'mise']
    return [Path(r).resolve() for r in roots if r]


def runs_under_mise(env: Mapping[str, str]) -> bool:
    """True when this Python is one mise installed: removing mise now would pull it out from under the uninstaller."""
    exe = Path(sys.executable).resolve()
    return any(root in exe.parents for root in _mise_roots(env))


def _tool(name: str, argv: list[str] | None, *, after: bool = False) -> list[list[str]] | str:
    if argv is None: return f'Remove {name} by hand: Solis does not know how it was installed.'
    if after: return f'Run this after Solis finishes (it uses that Python right now): {" ".join(argv)}'
    return [argv]


def tools(rec: dict | None, env: Mapping[str, str] | None = None) -> list[tuple[str, list | str]]:
    """(name, value) for each tool the setup installed, in removal order. A value is a list of commands, a list of
    file paths (Claude Code's own files), or a note. Removal order: mise last, since its Python runs this uninstaller."""
    t = (rec or {}).get('tools') or {}
    under = runs_under_mise(os.environ if env is None else env)
    out: list[tuple[str, list | str]] = []
    if t.get('claude') == 'npm': out.append(('Claude Code', [CLAUDE_NPM]))
    if t.get('claude') == 'script': out.append(('Claude Code', _claude_files()))
    if t.get('git'): out.append(('Git', _tool('Git', GIT.get(t['git']))))
    if t.get('mise_tools'): out.append(('Node 26 and Python 3.14', _tool('Node 26 and Python 3.14', MISE_TOOLS, after=under)))
    if t.get('mise'): out.append(('mise', _tool('mise', MISE.get(t['mise']), after=under)))
    return out


def homebrew_left(rec: dict | None) -> list[str]:
    """The line that says Homebrew stays, when the setup installed it. It is never offered for removal."""
    return [f'Left: Homebrew. {HOMEBREW_LEFT}'] if ((rec or {}).get('tools') or {}).get('homebrew') else []


def describe(value: list | str) -> list[str]:
    """The lines that show a tool's value to the person: commands, files to delete, or the note."""
    if isinstance(value, str): return [value]
    if value and isinstance(value[0], Path): return [f'delete {p}' for p in value]
    return [' '.join(argv) for argv in value]


def run_tool(name: str, value: list | str, call) -> list[str]:
    """Run a tool's commands with the terminal (call returns the exit code), or delete its files. Result lines."""
    if isinstance(value, str): return [f'Left: {name}. {value}']
    if value and isinstance(value[0], Path):
        out = []
        for p in value:
            try:
                if p.is_dir(): shutil.rmtree(p)
                elif p.exists(): p.unlink()
                else: continue
                out.append(f'Removed: {p}.')
            except OSError:
                out.append(f'Could not: remove {p} (delete it by hand).')
        return out
    out = []
    for argv in value:
        try: ok = call(argv) == 0
        except OSError: ok = False
        out.append(f'Removed: {name}.' if ok else f'Could not: remove {name}. Run it by hand: {" ".join(argv)}')
    return out
