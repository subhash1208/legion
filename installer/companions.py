"""Says once which of Solis's helper plugins are missing, and once when an old claude.ai copy of Legion is on. Solis works without them. Never raises."""
from __future__ import annotations
import json
from pathlib import Path

from tools.versions import as_tuple

from .floor import write_json_atomic

OLD_COPY = ('An older copy of this plugin, named legion, may also be on through the user\'s claude.ai account, so questions can come twice. '
            'To remove it: claude.ai, Customize, Plugins, legion, Remove.')


def missing(plugin_root: Path, claude_home: Path) -> list[str] | None:
    """Ids of the helper plugins not installed, under any marketplace; None when Claude Code's list does not show Solis itself."""
    wanted = json.loads((plugin_root / 'installer' / 'data' / 'plugins.json').read_text(encoding='utf-8'))['mandatory']
    plugins = json.loads((claude_home / 'plugins' / 'installed_plugins.json').read_text(encoding='utf-8'))['plugins']
    # a copy synced from claude.ai is not in this list, and its helpers may not be either, so nothing can be said there
    if not plugins.get('solis@legion'): return None
    names = {pid.rsplit('@', 1)[0] for pid, installs in plugins.items() if installs}
    return [p for p in wanted if p.endswith('@legion') and p.rsplit('@', 1)[0] not in names]


def old_copy(claude_home: Path) -> bool:
    """True when a claude.ai copy named legion, older than 0.9.0, is on and the local legion plugin is not. Unreadable counts as no."""
    try:
        plugins = json.loads((claude_home / 'plugins' / 'installed_plugins.json').read_text(encoding='utf-8'))['plugins']
        if plugins.get('legion@legion'): return False
        return any(as_tuple(json.loads(p.read_text(encoding='utf-8'))['version']) < (0, 9, 0)
                   for p in (claude_home / 'plugins' / 'synced').glob('*/legion/.claude-plugin/plugin.json'))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def check(plugin_root: Path, claude_home: Path, solis_home: Path) -> list[str]:
    """The lines about missing helper plugins and the old claude.ai copy, each said once; [] when there is nothing new."""
    try:
        path = solis_home / 'companions.json'
        try: record = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError): record = {}
        if not isinstance(record, dict): record = {}  # a damaged file counts as nothing said yet
        before, lines = dict(record), []
        try: gone = missing(plugin_root, claude_home)
        except (OSError, ValueError, KeyError, TypeError, AttributeError): gone = None  # unreadable: the old-copy line still counts
        if gone is not None and gone != record.get('said', []):
            record['said'] = gone  # first: a line that cannot be remembered would repeat in every chat
            if gone:
                names = ', '.join(p.rsplit('@', 1)[0] for p in gone)
                lines.append(f'Solis and its safety checks work, but these optional helper plugins are missing: {names}. You can add them after '
                             'they say yes, or they can run these themselves, one at a time: ' + ', then '.join(f'claude plugin install {p}' for p in gone) + '.')
        if old_copy(claude_home) and not record.get('old_copy'):
            record['old_copy'] = True
            lines.append(OLD_COPY)
        if record != before: write_json_atomic(path, record)
        return lines
    except Exception: return []
