"""After a real install: every mandatory plugin is installed and every MCP server connects. Used by CI."""
import json, shutil, subprocess, sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'installer' / 'data'


def claude(*args: str) -> str:
    exe = shutil.which('claude')
    if not exe: sys.exit('WHAT: claude was not found on PATH after the install.')
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=300).stdout


def main() -> int:
    want = json.loads((DATA / 'plugins.json').read_text(encoding='utf-8'))['mandatory']
    have = {p['id'] for p in json.loads(claude('plugin', 'list', '--json'))}
    names = json.loads((DATA / 'mcp.json').read_text(encoding='utf-8'))['servers']
    listed = claude('mcp', 'list')
    missing = [p for p in want if p not in have]
    down = [n for n in names if not any(l.startswith(n + ':') and 'Connected' in l for l in listed.splitlines())]
    for p in missing: print(f'WHAT: plugin {p} is not installed.')
    for n in down: print(f'WHAT: MCP server {n} is not connected.')
    if missing or down:
        print(listed)
        return 1
    print(f'install verified: {len(want)} plugins, {len(names)} MCP servers connected')
    return 0


if __name__ == '__main__':
    sys.exit(main())
