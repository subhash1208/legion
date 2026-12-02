"""Two MCP servers, installed once with npm from a lock file and run with node (never npx)."""
import json
from pathlib import Path

from .claude_cli import ClaudeCli
from .paths import legion_home
from .prereqs import MIN_NODE, parse_version
from .steps import Context, Outcome, Status, Step


def load_servers() -> dict[str, dict]:
    return json.loads((Path(__file__).parent / 'data' / 'mcp.json').read_text(encoding='utf-8'))['servers']


def entry_path(home: Path, package: str, entry: str) -> Path:
    return home / 'mcp' / 'node_modules' / package / entry


def _node_ok(ctx: Context) -> bool:
    r = ctx.run.run(['node', '--version'], timeout=30)
    v = parse_version(r.out) if r.code == 0 else None
    return bool(v and v[:len(MIN_NODE)] >= MIN_NODE)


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


def step_mcp(ctx: Context) -> Outcome:
    home, cli = legion_home(ctx.env), ClaudeCli(ctx.run)
    left, added, problems = [], [], []
    todo = {}
    for name, s in load_servers().items():
        if cli.mcp_exists(name): left.append(name)
        else: todo[name] = s
    if todo and not _node_ok(ctx):
        return Outcome(Status.FAILED, f'Node.js {MIN_NODE[0]} or newer is needed for the MCP servers and was not found. '
                                      'Run the installer again after Node.js is installed.')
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
        env = {k: v.replace('{legion_home}', str(home)) for k, v in s['env'].items()}
        r = cli.mcp_add(name, 'node', [str(entry)], env)
        if r.code != 0:
            problems.append(f'{name}: Claude Code could not register it ({r.err.strip() or "no details"})')
        else: added.append(name)
    msg = ''
    if left: msg += f'Already set up by you, left as it is: {", ".join(left)}. '
    if added: msg += f'Added: {", ".join(added)}. '
    if problems:
        return Outcome(Status.FAILED, msg + 'Problem: ' + '; '.join(problems) + '. Run the installer again to retry.')
    return Outcome(Status.DONE if added else Status.ALREADY, msg.strip())


STEP = Step('mcp', 'Add the memory and thinking tools',
            'These two small helper programs give Claude a memory between chats and a way to think step by step.',
            True, step_mcp)
