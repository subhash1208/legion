"""In-memory stand-in for claude, node, npm and git: answers from state, applies mutations, no real process."""
import json
from pathlib import Path

from installer.runner import Result, Runner


# marketplace name a real source resolves to (the name is declared inside the marketplace, not in the source)
SOURCE_NAMES = {'anthropics/claude-plugins-official': 'claude-plugins-official', 'trailofbits/skills': 'trailofbits',
                'michael-denyer/pstack-claude': 'pstack-claude', 'DietrichGebert/ponytail': 'ponytail',
                'subhash1208/legion': 'legion', 'subhash1208/legion-marketplace': 'legion'}
SOURCE_OF = {v: k for k, v in SOURCE_NAMES.items()}  # for legion the present address, the last one


class FakeClaude(Runner):
    def __init__(self, plugins=(), marketplaces=(), mcps=(), fail=(), node='v24.0.0', garbage=False, sources=None, mise_node=None,
                 commands=None, refs=None, errors=()):
        self.plugins, self.marketplaces, self.mcps = list(plugins), list(marketplaces), list(mcps)
        # (argv prefix, stderr text) pairs: that command exits 1 with the given text
        self.errors = [(tuple(p), text) for p, text in errors]
        # marketplace name -> source it points to; names not given default to their real public source
        self.sources = dict(sources or {})
        # marketplace name -> the #ref it was added with; list --json shows "ref" only for these
        self.refs = dict(refs if refs is not None else {} if 'legion' in self.sources else {'legion': 'main'})
        # server name -> the command line `claude mcp get` shows for it; a server added by mcp add shows its command
        self.commands = dict(commands or {})
        self.fail = {tuple(f) for f in fail}  # argv prefixes that exit 1
        self.node = node  # None means node is not installed
        self.mise_node = mise_node  # (absolute path, version) of the Node mise installed, or None
        self.garbage = garbage  # list commands print non-JSON
        self.calls: list[list[str]] = []
        self.mutations: list[list[str]] = []

    def run(self, argv, *, changes=False, timeout=600, env=None):
        argv = list(argv)
        self.calls.append(argv)
        if changes: self.mutations.append(argv)
        if any(tuple(argv[:len(f)]) == f for f in self.fail): return Result(1, '', 'failed on purpose')
        for prefix, text in self.errors:
            if tuple(argv[:len(prefix)]) == prefix: return Result(1, '', text)
        exe, rest = argv[0], argv[1:]
        if argv == ['mise', 'which', 'node']:
            return Result(0, self.mise_node[0] + '\n', '') if self.mise_node else Result(127, '', 'mise not found')
        if self.mise_node and exe == self.mise_node[0]: return Result(0, self.mise_node[1] + '\n', '')
        if exe == 'node':
            return Result(0, self.node + '\n', '') if self.node else Result(127, '', 'node not found')
        if exe == 'git': return Result(0, 'git version 2.45.0\n', '')
        if exe == 'npm': return self._npm(rest)
        if exe != 'claude': return Result(127, '', f'{exe} not found')
        if rest == ['--version']: return Result(0, '2.1.334 (Claude Code)\n', '')
        if rest[:3] == ['plugin', 'marketplace', 'list']:
            return self._json([{'name': m, 'source': 'github', 'repo': self.sources.get(m, SOURCE_OF.get(m, m)),
                                'installLocation': f'/fake/{m}', **({'ref': self.refs[m]} if m in self.refs else {})} for m in self.marketplaces])
        if rest[:2] == ['plugin', 'list']: return self._json([{'id': p, 'enabled': True} for p in self.plugins])
        if rest[:3] == ['plugin', 'marketplace', 'add']:
            # a source like owner/repo#ref names the marketplace by its repo name; the #ref is recorded, not used as a name
            source, _, ref = rest[3].partition('#')
            name = SOURCE_NAMES.get(source) or source.replace('\\', '/').rstrip('/').split('/')[-1]
            if name not in self.marketplaces: self.marketplaces.append(name)  # a known one now points at the new source
            self.sources[name] = source
            self.refs.pop(name, None)
            if ref: self.refs[name] = ref
            return Result(0, '', '')
        if rest[:3] == ['plugin', 'marketplace', 'remove']:
            self.refs.pop(rest[3], None)
            return self._drop(self.marketplaces, rest[3], 'marketplace')
        if rest[:2] == ['plugin', 'uninstall']: return self._drop(self.plugins, rest[2], 'plugin')
        if rest[:2] == ['plugin', 'install']:
            self.plugins.append(rest[2])
            return Result(0, '', '')
        if rest[:2] == ['plugin', 'update']: return Result(0, '', '')  # an installed plugin is updated in place
        if rest[:2] == ['mcp', 'get']:
            if rest[2] not in self.mcps: return Result(1, '', f'No MCP server named "{rest[2]}"')
            return Result(0, f'{rest[2]}\n  Command: {self.commands.get(rest[2], rest[2])}\n', '')
        if rest[:2] == ['mcp', 'remove']:
            self.commands.pop(rest[2], None)
            return self._drop(self.mcps, rest[2], 'MCP server')
        if rest[:2] == ['mcp', 'add']:
            # Like the real CLI: -e takes several values, so a name placed after -e is swallowed (an error).
            words = [w for w in rest[2:rest.index('--')] if w not in ('--scope', 'user')]
            if not words or words[0] == '-e':
                return Result(1, '', 'Invalid environment variable format')
            self.mcps.append(words[0])
            self.commands[words[0]] = ' '.join(rest[rest.index('--') + 1:])
            return Result(0, '', '')
        return Result(2, '', f'unexpected: {argv}')

    def _drop(self, items, name, what):
        if name not in items: return Result(1, '', f'No {what} named "{name}"')
        items.remove(name)
        return Result(0, '', '')

    def _json(self, data):
        return Result(0, 'not json' if self.garbage else json.dumps(data), '')

    def _npm(self, rest):
        if rest[:1] != ['ci'] or '--prefix' not in rest: return Result(2, '', f'unexpected npm: {rest}')
        prefix = Path(rest[rest.index('--prefix') + 1])
        for pkg in ('@modelcontextprotocol/server-memory', '@modelcontextprotocol/server-sequential-thinking'):
            entry = prefix / 'node_modules' / pkg / 'dist' / 'index.js'
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_text('// fake\n', encoding='utf-8')
        return Result(0, '', '')
