"""Two MCP servers, installed once with npm from a lock file and run with node (never npx). Node is optional."""
from __future__ import annotations

import json
from pathlib import Path

from . import receipt
from .claude_cli import ClaudeCli
from .paths import default_homes, solis_home
from .prereqs import MIN_NODE, find_node
from .steps import Context, Outcome, Status, Step


def load_servers() -> dict[str, dict]:
    return json.loads((Path(__file__).parent / 'data' / 'mcp.json').read_text(encoding='utf-8'))['servers']


def entry_path(home: Path, package: str, entry: str) -> Path:
    return home / 'mcp' / 'node_modules' / package / entry


def _npm_ci(ctx: Context, home: Path) -> str | None:
    """Copy the lock files into <home>/mcp and run `npm ci`. Returns an error text, or None on success."""
    dest = home / 'mcp'
    try:
        dest.mkdir(parents=True, exist_ok=True)
        for f in ('package.json', 'package-lock.json'):
            src = (Path(__file__).parent / 'data' / 'mcp-lock' / f).read_bytes()
            if not (dest / f).exists() or (dest / f).read_bytes() != src: (dest / f).write_bytes(src)
    except OSError as e:
        return str(e)
    r = ctx.run.run(['npm', 'ci', '--ignore-scripts', '--prefix', str(dest)], changes=True)
    return None if r.code == 0 else (r.err.strip() or 'no details')


def names_folder(folder: Path, text: str) -> bool:
    """Whether the text (a server's details) runs from the folder: forward slashes, case-insensitive, trailing slash."""
    needle = str(folder).replace('\\', '/').casefold().rstrip('/') + '/'
    return needle in text.replace('\\', '/').casefold()


def step_mcp(ctx: Context) -> Outcome:
    home, cli = solis_home(ctx.env), ClaudeCli(ctx.run)
    old = default_homes()[1]
    left, added, problems, moving, todo, details = [], [], [], [], {}, {}
    for name, s in load_servers().items():
        if not cli.mcp_exists(name):
            todo[name] = s
            continue
        details[name] = cli.mcp_details(name)
        if home != old and names_folder(old, details[name]):  # still runs from the old folder: register it again
            todo[name] = s
            moving.append(name)
        else: left.append(name)
    node = find_node(ctx.run) if todo else None
    if todo and not node:
        return Outcome(Status.SKIPPED, 'Skipped two optional helpers (memory and step-by-step thinking): '
                                       f'Node.js {MIN_NODE[0]} or newer was not found.')
    if todo and ctx.options.dry_run:  # no folder, no npm: say what would happen
        return Outcome(Status.DONE, f'Would add: {", ".join(todo)}.')
    npm_err = None
    if any(not entry_path(home, s['package'], s['entry']).exists() for s in todo.values()):
        ctx.ui.say('  Installing the MCP servers (helper programs Claude can call) with their exact pinned dependencies.')
        npm_err = _npm_ci(ctx, home)
    for name, s in todo.items():
        entry = entry_path(home, s['package'], s['entry'])
        if not entry.exists():
            problems.append(f'{name}: npm could not install {s["package"]} ({npm_err or "no details"})')
            continue
        if name in moving and cli.mcp_remove(name).code != 0:  # the old registration goes only once its replacement is ready
            problems.append(f'{name}: could not remove its old registration')
            continue
        env = {k: v.replace('{solis_home}', str(home)) for k, v in s['env'].items()}
        r = cli.mcp_add(name, node[0], [str(entry)], env)  # the exact Node found, not whichever comes first on PATH
        if r.code != 0:
            problems.append(f'{name}: Claude Code could not register it ({r.err.strip() or "no details"})')
        else: added.append(name)
    # A server registered before this record, but running from Solis's folder, is Solis's too (uninstall asks the same).
    owned = [n for n in left if names_folder(home, details[n])]
    if not ctx.options.dry_run: receipt.note(home, mcp=added + owned)  # a dry run writes no record
    msg = ''
    if left: msg += f'Already set up, left as it is: {", ".join(left)}. '
    if added: msg += f'Added: {", ".join(added)}. '
    moved = [n for n in added if n in moving]
    if moved: msg += f'Moved to the new folder: {", ".join(moved)}. '
    if problems:
        return Outcome(Status.FAILED, '; '.join(problems) + '. Run the installer again to retry. ' + msg.strip())
    return Outcome(Status.DONE if added else Status.ALREADY, msg.strip())


STEP = Step('mcp', 'Add the memory and thinking tools',
            'These two small helper programs give Claude a memory between chats and a way to think step by step.',
            True, step_mcp)
