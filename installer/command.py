"""Installer step: the `legion` command for the user's own terminal, and Legion's agents for the first session.

With the full setup, Claude runs the installer's shim (the `legion` script in ~/.local/bin): from PATH, or, when that
folder is not on PATH, through a shell function that hooks/session-rules.py sets up at session start. With only the plugin,
that function runs the plugin's launcher/legion (claude.ai refuses a plugin with a top-level bin/ folder). The user's
terminal gets ~/.local/bin/legion (and legion.cmd on Windows), which runs a copy of this code in <LEGION_HOME>/app with the
pinned Python. Claude cannot change that folder (settings-guard), so the command that loosens security cannot be edited by a session."""
import json, os, shutil
from pathlib import Path

from . import profile, routing_apply
from .floor import write_atomic
from .paths import claude_home, legion_home
from .steps import Context, Outcome, Status, Step

ROOT = Path(__file__).resolve().parents[1]
PARTS = ('installer', 'tools', 'routing', 'agent-templates', '.claude-plugin', 'engine', 'lifecycle')


def bin_dir(env) -> Path:
    return Path(env['LEGION_BIN']) if env.get('LEGION_BIN') else Path.home() / '.local' / 'bin'


SCRIPT_MARK = 'legion: Legion settings command'  # the comment line both shims carry; a user's own `legion` lacks it


def legion_scripts(env) -> list[Path]:
    """The legion shims in bin_dir that Legion wrote (they carry SCRIPT_MARK)."""
    out, bins = [], bin_dir(env)
    for name in ('legion', 'legion.cmd'):
        p = bins / name
        try: text = p.read_text(encoding='utf-8', errors='replace')
        except OSError: continue
        if SCRIPT_MARK in text: out.append(p)
    return out


def _files(root: Path) -> dict[str, bytes]:
    out = {}
    for part in PARTS:
        for p in (root / part).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:
                out[p.relative_to(root).as_posix()] = p.read_bytes()
    return out


def _copy_with_version(root: Path) -> dict[str, bytes]:
    """The copied files, plus VERSION: the plugin version this copy came from (the session warns when it is older than the plugin)."""
    version = json.loads((root / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
    return {**_files(root), 'VERSION': (version + '\n').encode('utf-8')}


# -P (no cwd on sys.path) needs Python 3.11; dropping the "" entry before importing anything does the same on 3.9+. Single quotes only, so it
# sits inside both '...' (sh) and "..." (cmd).
RUN = "import sys; sys.path[0] == '' and sys.path.pop(0); import runpy; runpy.run_module('installer.legion_cli', run_name='__main__', alter_sys=True)"


def sh_quote(text: str) -> str:
    """The text in single quotes for sh; an apostrophe becomes '\\'' (close, escaped quote, reopen)."""
    return "'" + text.replace("'", "'\\''") + "'"


def shims(app: Path, python: str) -> dict[str, str]:
    sh = ('#!/bin/sh\n# legion: Legion settings command, written by the Legion installer.\n'
          f"PYTHONPATH={sh_quote(app.as_posix())} exec {sh_quote(python)} -B -c '{RUN.replace(chr(39), chr(34))}' \"$@\"\n")
    cmd = ('@echo off\r\nrem legion: Legion settings command, written by the Legion installer.\r\n'
           f'setlocal\r\nset "PYTHONPATH={app}"\r\n"{python}" -B -c "{RUN}" %*\r\n')
    return {'legion': sh, 'legion.cmd': cmd} if os.name == 'nt' else {'legion': sh}


def step_command(ctx: Context) -> Outcome:
    home, dry = legion_home(ctx.env), ctx.options.dry_run
    try: python = (home / 'python').read_text(encoding='utf-8').strip()
    except OSError: python = ''
    if not python and not dry:
        return Outcome(Status.FAILED, f'{home / "python"} is missing, so the legion command has no Python. Run the installer again.')
    app, bins = home / 'app', bin_dir(ctx.env)
    want = _copy_with_version(ROOT)
    have = _files(app) if app.exists() else {}
    if (app / 'VERSION').exists():
        have['VERSION'] = (app / 'VERSION').read_bytes()
    todo = []
    if want != have: todo.append('copy')
    scripts = shims(app, python or 'python')
    stale = [n for n, text in scripts.items() if not (bins / n).exists() or (bins / n).read_bytes() != text.encode('utf-8')]
    if stale: todo.append('shims')
    if dry:
        return Outcome(Status.DONE, f'Would set up the legion command in {bins} and Legion\'s agents.') if todo else Outcome(Status.ALREADY)
    if 'copy' in todo:
        new = home / 'app.new'
        shutil.rmtree(new, ignore_errors=True)
        for rel, data in want.items():
            (new / rel).parent.mkdir(parents=True, exist_ok=True)
            (new / rel).write_bytes(data)
        shutil.rmtree(app, ignore_errors=True)
        os.replace(new, app)
    for name in stale:
        write_atomic(bins / name, scripts[name])
        if name == 'legion': (bins / name).chmod(0o755)
    plan = (profile.read(home) or {}).get('plan') or None  # None: no plan chosen yet, so the main model stays as it is
    agents = routing_apply.apply(ROOT, claude_home(ctx.env), home, plan)
    if not todo and not agents:
        return Outcome(Status.ALREADY)
    on_path = any(Path(p) == bins for p in ctx.env.get('PATH', '').split(os.pathsep) if p)
    fix = 'add it to your user Path in Windows Settings' if os.name == 'nt' else f'add `export PATH="{bins}:$PATH"` to your shell profile'
    where = ('Type `legion` in a new terminal' if on_path else
             f'Run {bins / "legion"} in a terminal. That folder is not on your PATH: to type `legion` in your own terminal, {fix}')
    return Outcome(Status.DONE, f'{where} to see or change your Legion settings.' + ''.join('\n' + line for line in agents))


STEP = Step('command', 'Add the legion command',
            'It lets you see and change Legion\'s settings, and it is the only way to loosen security: from your own terminal.',
            True, step_command)
