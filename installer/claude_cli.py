"""The only place that knows the claude command line. Reads never raise; changes return a Result."""
from __future__ import annotations
import json
from pathlib import Path

from .runner import Result, Runner


class ClaudeCli:
    def __init__(self, run: Runner):
        self.run = run

    def _names(self, argv: list[str], key: str) -> set[str]:
        r = self.run.run(['claude', *argv])
        try:
            return {str(x[key]) for x in json.loads(r.out)} if r.code == 0 else set()
        except (ValueError, KeyError, TypeError):
            return set()  # unreadable output counts as "nothing there"

    def available(self) -> bool:
        return self.run.run(['claude', '--version']).code == 0

    def marketplace_names(self) -> set[str]:
        return self.marketplace_names_or_none() or set()

    def marketplace_names_or_none(self) -> set[str] | None:
        """Marketplace names, or None when the list call failed or its output is unreadable."""
        found = self.marketplace_folders_or_none()
        return None if found is None else set(found)

    def marketplace_folders_or_none(self) -> dict[str, str] | None:
        """Marketplace name -> the folder holding its files ('' when not given), or None like marketplace_names_or_none."""
        r = self.run.run(['claude', 'plugin', 'marketplace', 'list', '--json'])
        try:
            return {str(x['name']): str(x.get('installLocation') or '') for x in json.loads(r.out)} if r.code == 0 else None
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

    def marketplace_sources(self) -> dict[str, str]:
        """Marketplace name -> where it points (repo, path or url, else source), plus '#ref' when pinned. Unreadable output gives {}."""
        r = self.run.run(['claude', 'plugin', 'marketplace', 'list', '--json'])
        try:
            return {str(x['name']): str(x.get('repo') or x.get('path') or x.get('url') or x['source']) + (f'#{x["ref"]}' if x.get('ref') else '')
                    for x in json.loads(r.out)} if r.code == 0 else {}
        except (ValueError, KeyError, TypeError):
            return {}

    @staticmethod
    def offers(folder: str, plugin: str) -> bool:
        """True when the marketplace.json in folder lists the plugin; anything unreadable counts as no."""
        if not folder: return False
        try:
            data = json.loads((Path(folder) / '.claude-plugin' / 'marketplace.json').read_text(encoding='utf-8'))
            return any(p['name'] == plugin for p in data['plugins'])
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def marketplace_add(self, source: str) -> Result:
        return self.run.run(['claude', 'plugin', 'marketplace', 'add', source, '--scope', 'user'], changes=True)

    def plugin_ids(self) -> set[str]:
        return self._names(['plugin', 'list', '--json'], 'id')

    def install_path(self, plugin_id: str) -> str | None:
        """Where Claude Code keeps the plugin's files; None when it is not listed or the output is unreadable."""
        r = self.run.run(['claude', 'plugin', 'list', '--json'])
        try:
            return next((str(x['installPath']) for x in json.loads(r.out) if x.get('id') == plugin_id), None) if r.code == 0 else None
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

    def plugin_install(self, plugin_id: str) -> Result:
        return self.run.run(['claude', 'plugin', 'install', plugin_id, '--scope', 'user'], changes=True)

    def mcp_exists(self, name: str) -> bool:
        # verified 2026-12-03 on claude 2.1.334: `claude mcp get <unknown>` exits 1, so the exit code is enough
        return self.run.run(['claude', 'mcp', 'get', name]).code == 0

    def mcp_add(self, name: str, command: str, args: list[str], env: dict[str, str]) -> Result:
        # --scope user always (default is local); everything after -- is the server's own command line.
        # The name comes before -e: -e takes several values and would swallow a name placed after it.
        e = [x for k, v in env.items() for x in ('-e', f'{k}={v}')]
        return self.run.run(['claude', 'mcp', 'add', '--scope', 'user', name, *e, '--', command, *args], changes=True)

    def mcp_details(self, name: str) -> str:
        """The text `claude mcp get` prints for a server (it names the command it runs); '' when it fails."""
        r = self.run.run(['claude', 'mcp', 'get', name])
        return r.out if r.code == 0 else ''

    def mcp_remove(self, name: str) -> Result:
        return self.run.run(['claude', 'mcp', 'remove', name, '--scope', 'user'], changes=True)

    def plugin_uninstall(self, plugin_id: str) -> Result:
        return self.run.run(['claude', 'plugin', 'uninstall', plugin_id, '--scope', 'user'], changes=True)

    def marketplace_remove(self, name: str) -> Result:
        return self.run.run(['claude', 'plugin', 'marketplace', 'remove', name], changes=True)
