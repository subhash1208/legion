"""After a real install: every mandatory plugin is installed and every MCP server connects. Used by CI."""
import json, os, shutil, subprocess, sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'installer' / 'data'


def claude(*args: str) -> str:
    exe = shutil.which('claude')
    if not exe: sys.exit('WHAT: claude was not found on PATH after the install.')
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=300).stdout


def pinned_python_problem() -> str | None:
    """The hooks run the Python named in <legion home>/python; it must exist and run as 3.13 or newer."""
    home = Path(os.environ.get('LEGION_HOME') or Path.home() / '.legion')
    try: exe = (home / 'python').read_text(encoding='utf-8').strip()
    except OSError: return f'{home / "python"} is missing, so the hooks have no pinned Python.'
    try:
        r = subprocess.run([exe, '-c', 'import sys; sys.exit(sys.version_info < (3, 13))'], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError): return f'the pinned Python {exe} does not run.'
    return None if r.returncode == 0 else f'the pinned Python {exe} does not run, or is older than 3.13.'


def legion_command_problem() -> str | None:
    """The terminal `legion` command runs, and the routed agents exist for the first session."""
    bins = Path(os.environ.get('LEGION_BIN') or Path.home() / '.local' / 'bin')
    shim = bins / ('legion.cmd' if os.name == 'nt' else 'legion')
    if not shim.exists(): return f'the legion command was not written to {shim}.'
    argv = ['cmd', '/c', str(shim), 'profile'] if os.name == 'nt' else ['sh', str(shim), 'profile']
    r = subprocess.run(argv, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    if 'No Legion profile yet' not in r.stdout: return f'`legion profile` did not run: {r.stdout}{r.stderr}'
    claude_dir = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')
    if not (claude_dir / 'agents' / 'legion-reviewer.md').exists(): return "Legion's agents were not written."
    return None


def main() -> int:
    want = json.loads((DATA / 'plugins.json').read_text(encoding='utf-8'))['mandatory']
    have = {p['id'] for p in json.loads(claude('plugin', 'list', '--json'))}
    names = json.loads((DATA / 'mcp.json').read_text(encoding='utf-8'))['servers']
    listed = claude('mcp', 'list')
    missing = [p for p in want if p not in have]
    down = [n for n in names if not any(l.startswith(n + ':') and 'Connected' in l for l in listed.splitlines())]
    pin = pinned_python_problem() or legion_command_problem()
    if pin: print(f'WHAT: {pin}')
    for p in missing: print(f'WHAT: plugin {p} is not installed.')
    for n in down: print(f'WHAT: MCP server {n} is not connected.')
    if missing or down or pin:
        print(listed)
        return 1
    print(f'install verified: {len(want)} plugins, {len(names)} MCP servers connected, legion command runs')
    return 0


if __name__ == '__main__':
    sys.exit(main())
