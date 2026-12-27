"""A 0.8.1-shaped Legion install in a temp folder: the folder, marked files and settings that Legion 0.8.1 left behind."""
import json, os
from pathlib import Path
from unittest import mock

LEGION_HOME_FILES = {'app/VERSION': '0.8.1\r\n', 'profile.json': '{}', 'security.json': '{"mode": "manual"}',
                     'installed.json': '{"version": 1, "plugins": ["legion@legion"], "marketplaces": ["legion"], "mcp": ["memory"]}\n', 'python': '/usr/bin/python3\n', 'memory.jsonl': '{"k": 1}\n'}
OLD_RULES = ['Edit(~/.legion/security.json)', 'Edit(~/.legion/python)']
LEGION_SHIM = '#!/bin/sh\n# legion: Legion settings command\nexec solis "$@"\n'


def old_home(home: Path, files=LEGION_HOME_FILES) -> Path:
    """Writes ~/.legion as 0.8.1 left it: the own files, the python pin and what Claude remembers."""
    for name, text in files.items():
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_bytes(text.encode('utf-8'))  # bytes: no Windows newline translation
    return home


def old_claude(claude: Path, home: Path) -> None:
    """Claude's settings with the 0.8.1 rules and marketplace, and one routed agent."""
    claude.mkdir(parents=True, exist_ok=True)
    rules = {'permissions': {'deny': OLD_RULES}}
    market = {'legion': {'source': {'source': 'github', 'repo': 'subhash1208/legion'}}}
    (claude / 'settings.json').write_text(json.dumps({**rules, 'extraKnownMarketplaces': market}), encoding='utf-8')
    (claude / 'agents').mkdir(exist_ok=True)
    (claude / 'agents' / 'legion-routed.md').write_text('<!-- legion-routed 0.8.1 -->\n# routed\n', encoding='utf-8')
    (claude / 'agents' / 'legion-mine.md').write_text('# my own agent, no mark\n', encoding='utf-8')


def isolated_home(tmp: Path):
    """Patches HOME and USERPROFILE to tmp so Path.home() never reaches the real folder."""
    return mock.patch.dict(os.environ, {'HOME': str(tmp), 'USERPROFILE': str(tmp)})


def snapshot(folder: Path) -> dict:
    """Every file under folder with its bytes, for before-and-after comparisons."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob('*')) if p.is_file()}
