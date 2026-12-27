"""Installer step: the `solis` command for the user's own terminal, and Solis's agents for the first session.

With the full setup, Claude runs the installer's shim (the `solis` script in ~/.local/bin): from PATH, or, when that
folder is not on PATH, through a shell function that hooks/session-rules.py sets up at session start. With only the plugin,
that function runs the plugin's launcher/solis (claude.ai refuses a plugin with a top-level bin/ folder). The user's
terminal gets ~/.local/bin/solis (and solis.cmd on Windows), which runs a copy of this code in <SOLIS_HOME>/app with the
pinned Python. Claude cannot change that folder (settings-guard), so the command that loosens security cannot be edited by a session."""
import json, os, shutil
from pathlib import Path

from . import profile, routing_apply
from .floor import write_atomic
from .paths import claude_home, env_value, solis_home
from .steps import Context, Outcome, Status, Step

ROOT = Path(__file__).resolve().parents[1]
PARTS = ('installer', 'tools', 'routing', 'agent-templates', '.claude-plugin', 'engine', 'lifecycle')


def bin_dir(env) -> Path:
    custom = env_value(env, 'BIN')
    return Path(custom) if custom else Path.home() / '.local' / 'bin'


SCRIPT_MARKS = ('solis: Solis settings command', 'legion: Legion settings command')  # the comment line the shims carry; a user's own `solis` lacks it
OLD_SCRIPTS = {'legion': 'solis', 'legion.cmd': 'solis.cmd'}  # an old shim that Solis wrote is rewritten with the new text


def _marked(p: Path) -> bool:
    try: text = p.read_text(encoding='utf-8', errors='replace')
    except OSError: return False
    return any(mark in text for mark in SCRIPT_MARKS)


def solis_scripts(env) -> list[Path]:
    """The solis and legion shims in bin_dir that Solis wrote (they carry a SCRIPT_MARKS line)."""
    bins = bin_dir(env)
    return [p for p in (bins / n for n in ('solis', 'solis.cmd', 'legion', 'legion.cmd')) if _marked(p)]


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
RUN = "import sys; sys.path[0] == '' and sys.path.pop(0); import runpy; runpy.run_module('installer.solis_cli', run_name='__main__', alter_sys=True)"


def sh_quote(text: str) -> str:
    """The text in single quotes for sh; an apostrophe becomes '\\'' (close, escaped quote, reopen)."""
    return "'" + text.replace("'", "'\\''") + "'"


def shims(app: Path, python: str) -> dict[str, str]:
    sh = ('#!/bin/sh\n# solis: Solis settings command, written by the Solis installer.\n'
          f"PYTHONPATH={sh_quote(app.as_posix())} exec {sh_quote(python)} -B -c '{RUN.replace(chr(39), chr(34))}' \"$@\"\n")
    cmd = ('@echo off\r\nrem solis: Solis settings command, written by the Solis installer.\r\n'
           f'setlocal\r\nset "PYTHONPATH={app}"\r\n"{python}" -B -c "{RUN}" %*\r\n')
    return {'solis': sh, 'solis.cmd': cmd} if os.name == 'nt' else {'solis': sh}


def step_command(ctx: Context) -> Outcome:
    home, dry = solis_home(ctx.env), ctx.options.dry_run
    try: python = (home / 'python').read_text(encoding='utf-8').strip()
    except OSError: python = ''
    if not python and not dry:
        return Outcome(Status.FAILED, f'{home / "python"} is missing, so the solis command has no Python. Run the installer again.')
    app, bins = home / 'app', bin_dir(ctx.env)
    want = _copy_with_version(ROOT)
    have = _files(app) if app.exists() else {}
    if (app / 'VERSION').exists():
        have['VERSION'] = (app / 'VERSION').read_bytes()
    todo = []
    if want != have: todo.append('copy')
    scripts = shims(app, python or 'python')
    targets = {**scripts, **{old: scripts[new] for old, new in OLD_SCRIPTS.items() if new in scripts and _marked(bins / old)}}
    stale = [n for n, text in targets.items() if not (bins / n).exists() or (bins / n).read_bytes() != text.encode('utf-8')]
    if stale: todo.append('shims')
    if dry:
        return Outcome(Status.DONE, f'Would set up the solis command in {bins} and Solis\'s agents.') if todo else Outcome(Status.ALREADY)
    if 'copy' in todo:
        new = home / 'app.new'
        shutil.rmtree(new, ignore_errors=True)
        for rel, data in want.items():
            (new / rel).parent.mkdir(parents=True, exist_ok=True)
            (new / rel).write_bytes(data)
        shutil.rmtree(app, ignore_errors=True)
        os.replace(new, app)
    for name in stale:
        write_atomic(bins / name, targets[name])
        if name in ('solis', 'legion'): (bins / name).chmod(0o755)
    plan = (profile.read(home) or {}).get('plan') or None  # None: no plan chosen yet, so the main model stays as it is
    agents = routing_apply.apply(ROOT, claude_home(ctx.env), home, plan)
    if not todo and not agents:
        return Outcome(Status.ALREADY)
    on_path = any(Path(p) == bins for p in ctx.env.get('PATH', '').split(os.pathsep) if p)
    fix = 'add it to your user Path in Windows Settings' if os.name == 'nt' else f'add `export PATH="{bins}:$PATH"` to your shell profile'
    where = ('Type `solis` in a new terminal' if on_path else
             f'Run {bins / "solis"} in a terminal. That folder is not on your PATH: to type `solis` in your own terminal, {fix}')
    return Outcome(Status.DONE, f'{where} to see or change your Solis settings.' + ''.join('\n' + line for line in agents))


STEP = Step('command', 'Add the solis command',
            'It lets you see and change Solis\'s settings, and it is the only way to loosen security: from your own terminal.',
            True, step_command)
