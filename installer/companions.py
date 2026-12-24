"""Says once which of Legion's helper plugins are missing. Legion works without them. Never raises."""
from __future__ import annotations
import json
from pathlib import Path

from .floor import write_json_atomic


def missing(plugin_root: Path, claude_home: Path) -> list[str] | None:
    """Ids of the helper plugins not installed, under any marketplace; None when Claude Code's list does not show Legion itself."""
    wanted = json.loads((plugin_root / 'installer' / 'data' / 'plugins.json').read_text(encoding='utf-8'))['mandatory']
    plugins = json.loads((claude_home / 'plugins' / 'installed_plugins.json').read_text(encoding='utf-8'))['plugins']
    # a copy synced from claude.ai is not in this list, and its helpers may not be either, so nothing can be said there
    if not plugins.get('legion@legion'): return None
    names = {pid.rsplit('@', 1)[0] for pid, installs in plugins.items() if installs}
    return [p for p in wanted if p.endswith('@legion') and p.rsplit('@', 1)[0] not in names]


def check(plugin_root: Path, claude_home: Path, legion_home: Path) -> list[str]:
    """The line naming missing helper plugins; [] when none are missing or the same ones were already named."""
    try:
        gone = missing(plugin_root, claude_home)
        if gone is None: return []
        path = legion_home / 'companions.json'
        try: said = json.loads(path.read_text(encoding='utf-8'))['said']
        except (OSError, ValueError, KeyError, TypeError): said = []
        if gone == said: return []
        write_json_atomic(path, {'said': gone})  # first: a line that cannot be remembered would repeat in every chat
        if not gone: return []
        names = ', '.join(p.rsplit('@', 1)[0] for p in gone)
        return [f'Legion and its safety checks work, but these optional helper plugins are missing: {names}. You can add them after '
                'they say yes, or they can run these themselves, one at a time: ' + ', then '.join(f'claude plugin install {p}' for p in gone) + '.']
    except Exception: return []
