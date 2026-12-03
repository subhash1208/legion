"""Review and move the pinned community plugins in .claude-plugin/marketplace.json.

  python tools/plugin_pins.py check                 pinned sha, upstream HEAD and a compare link per plugin
  python tools/plugin_pins.py bump <plugin> <sha>   move one pin, after you reviewed the compare link
Nothing moves by itself: bump is always a deliberate command.
"""
import json, re, subprocess, sys
from pathlib import Path

MARKETPLACE = Path(__file__).resolve().parents[1] / '.claude-plugin' / 'marketplace.json'
SHA = re.compile(r'^[0-9a-f]{40}$')


def repo_of(source: dict) -> str:
    r = source.get('repo') or source['url']
    return re.sub(r'(^https://github\.com/|\.git$)', '', r)


def pinned(data: dict) -> dict[str, dict]:
    return {p['name']: p['source'] for p in data['plugins'] if isinstance(p['source'], dict) and 'sha' in p['source']}


def ls_remote_head(repo: str) -> str:
    out = subprocess.run(['git', 'ls-remote', f'https://github.com/{repo}', 'HEAD'],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    return out.split()[0]


def check(data: dict, head=ls_remote_head) -> list[str]:
    lines = []
    for name, src in pinned(data).items():
        repo, sha = repo_of(src), src['sha']
        try: up = head(repo)
        except Exception as e: lines.append(f'{name}: {repo} pinned {sha}; upstream HEAD unknown ({e})'); continue
        state = 'up to date' if up == sha else f'review: https://github.com/{repo}/compare/{sha}...{up}'
        lines.append(f'{name}: {repo} pinned {sha}; upstream HEAD {up}; {state}')
    return lines


def bump(data: dict, name: str, sha: str) -> None:
    if not SHA.match(sha): raise ValueError('sha must be 40 lowercase hex characters')
    src = pinned(data).get(name)
    if src is None: raise ValueError(f'no pinned plugin named {name}')
    src['sha'] = sha


def main(argv: list[str]) -> int:
    data = json.loads(MARKETPLACE.read_text(encoding='utf-8'))
    try:
        if argv[:1] == ['check'] and len(argv) == 1: print('\n'.join(check(data)))
        elif argv[:1] == ['bump'] and len(argv) == 3:
            bump(data, argv[1], argv[2])
            MARKETPLACE.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
            print(f'{argv[1]} now pinned to {argv[2]}')
        else: print(__doc__); return 2
    except ValueError as e:
        print(f'error: {e}'); return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
