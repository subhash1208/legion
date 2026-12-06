"""After a real install: every mandatory plugin is installed and every MCP server connects. Used by CI."""
from __future__ import annotations
import json, os, queue, shutil, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from installer import mcp as installer_mcp  # noqa: E402
from installer.paths import legion_home  # noqa: E402

DATA = ROOT / 'installer' / 'data'
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "legion-verify", "version": "0"}}}


def claude(*args: str) -> str:
    exe = shutil.which('claude')
    if not exe: sys.exit('WHAT: claude was not found on PATH after the install.')
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=300).stdout


def _pump(stdout, lines: queue.Queue) -> None:
    for line in stdout: lines.put(line)
    lines.put(None)  # EOF


def handshake(argv: list[str], env: dict[str, str], timeout: float = 60) -> bool:
    """Start the MCP server and check it answers `initialize`. CI's `claude mcp list` runs no health check."""
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env={**os.environ, **env}, text=True, encoding='utf-8')
    except OSError: return False
    lines: queue.Queue = queue.Queue()
    threading.Thread(target=_pump, args=(proc.stdout, lines), daemon=True).start()
    try:
        proc.stdin.write(json.dumps(INIT) + '\n')
        proc.stdin.flush()
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            try: line = lines.get(timeout=left)
            except queue.Empty: break
            if line is None: break
            try: data = json.loads(line)
            except ValueError: continue
            if isinstance(data, dict) and data.get('id') == 1 and 'serverInfo' in (data.get('result') or {}): return True
        return False
    except OSError: return False  # the server exited before reading the request
    finally:
        proc.kill()
        proc.wait()
        for pipe in (proc.stdin, proc.stdout):  # no ResourceWarning for the pipes
            try: pipe.close()
            except OSError: pass


def pinned_python_problem() -> str | None:
    """The hooks run the Python named in <legion home>/python; it must exist and run as 3.9 or newer."""
    home = Path(os.environ.get('LEGION_HOME') or Path.home() / '.legion')
    try: exe = (home / 'python').read_text(encoding='utf-8').strip()
    except OSError: return f'{home / "python"} is missing, so the hooks have no pinned Python.'
    try:
        r = subprocess.run([exe, '-c', 'import sys; sys.exit(sys.version_info < (3, 9))'], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError): return f'the pinned Python {exe} does not run.'
    return None if r.returncode == 0 else f'the pinned Python {exe} does not run, or is older than 3.9.'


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


def server_config_problem(name: str, s: dict) -> str | None:
    missing = [k for k in ('package', 'entry') if not s.get(k)]
    return f'MCP server {name} has no {" or ".join(missing)} in installer/data/mcp.json.' if missing else None


def server_up(name: str, s: dict, listed: str) -> bool:
    """Connected per `claude mcp list`, or, when Claude Code only says 'Not checked', answers initialize itself."""
    line = next((l for l in listed.splitlines() if l.startswith(name + ':')), '')
    if 'Connected' in line: return True
    if 'Not checked' not in line: return False
    if server_config_problem(name, s): return False
    node = shutil.which('node')
    home = legion_home(os.environ)
    env = {k: v.replace('{legion_home}', str(home)) for k, v in s.get('env', {}).items()}
    return bool(node) and handshake([node, str(installer_mcp.entry_path(home, s['package'], s['entry']))], env)


def main() -> int:
    want = json.loads((DATA / 'plugins.json').read_text(encoding='utf-8'))['mandatory']
    have = {p['id'] for p in json.loads(claude('plugin', 'list', '--json'))}
    servers = installer_mcp.load_servers()
    listed = claude('mcp', 'list')
    missing = [p for p in want if p not in have]
    down = [n for n in servers if not server_up(n, servers[n], listed)]
    pin = pinned_python_problem() or legion_command_problem()
    if pin: print(f'WHAT: {pin}')
    bad = [p for n in servers if (p := server_config_problem(n, servers[n]))]
    for p in bad: print(f'WHAT: {p}')
    for p in missing: print(f'WHAT: plugin {p} is not installed.')
    for n in down: print(f'WHAT: MCP server {n} is not connected.')
    if missing or down or pin or bad:
        print(listed)
        return 1
    print(f'install verified: {len(want)} plugins, {len(servers)} MCP servers connected, legion command runs')
    return 0


if __name__ == '__main__':
    sys.exit(main())
