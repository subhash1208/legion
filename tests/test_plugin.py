import json, re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = re.compile(r'^sh "\$\{CLAUDE_PLUGIN_ROOT\}/hooks/run\.sh" ([a-z-]+)$')


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf-8'))


def commands():
    return [h['command'] for groups in load('hooks/hooks.json')['hooks'].values()
            for group in groups for h in group['hooks']]


class PluginTest(unittest.TestCase):
    def test_manifest(self):
        m = load('.claude-plugin/plugin.json')
        self.assertEqual((m['name'], m['license']), ('legion', 'Apache-2.0'))
        self.assertRegex(m['version'], r'^\d+\.\d+\.\d+$')
        headings = [line.rstrip() for line in (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8').splitlines()]
        self.assertIn(f"## {m['version']}", headings)

    def test_helper_plugins_are_shipped_but_not_required(self):
        self.assertNotIn('dependencies', load('.claude-plugin/plugin.json'))  # a missing one would stop Legion and its guards from loading
        listed = {f"{p['name']}@legion" for p in load('.claude-plugin/marketplace.json')['plugins']}
        ours = {p for p in load('installer/data/plugins.json')['mandatory'] if p.endswith('@legion')}
        self.assertEqual(ours, {'legion@legion', 'ponytail@legion', 'property-based-testing@legion', 'mutation-testing@legion'})
        self.assertLessEqual(ours, listed)

    def test_full_bundle_brings_legion_and_its_helpers(self):
        entry, = [p for p in load('.claude-plugin/marketplace.json')['plugins'] if p['name'] == 'legion-full']
        bundle = load(entry['source'][2:] + '/.claude-plugin/plugin.json')
        self.assertEqual(bundle['name'], 'legion-full')
        ours = {p.rsplit('@', 1)[0] for p in load('installer/data/plugins.json')['mandatory'] if p.endswith('@legion')}
        self.assertEqual(set(bundle['dependencies']), ours)  # bare names resolve in Legion's own marketplace

    def test_marketplace_lists_plugin(self):
        plugins = load('.claude-plugin/marketplace.json')['plugins']
        self.assertTrue([p for p in plugins if p['name'] == 'legion' and p['source'] == './'])

    def test_pinned_marketplace_entries_have_full_sha(self):
        pinned = [p for p in load('.claude-plugin/marketplace.json')['plugins'] if isinstance(p['source'], dict)]
        self.assertEqual({p['name'] for p in pinned}, {'ponytail', 'property-based-testing', 'mutation-testing', 'pstack'})
        for p in pinned:
            self.assertRegex(p['source']['sha'], r'^[0-9a-f]{40}$', p['name'])

    def test_hook_commands_braced_and_quoted(self):
        cmds = commands()
        self.assertTrue(cmds)
        self.assertEqual([c for c in cmds if not COMMAND.match(c)], [])

    def test_hook_scripts_exist(self):
        missing = {COMMAND.match(c).group(1) + '.py' for c in commands()} - {p.name for p in (ROOT / 'hooks').glob('*.py')}
        self.assertEqual(missing, set())


class SubdirSourceTest(unittest.TestCase):
    def test_git_subdir_urls_are_full_https(self):
        # the owner/repo shorthand failed live with "Could not read from remote repository"
        for p in load('.claude-plugin/marketplace.json')['plugins']:
            src = p['source']
            if isinstance(src, dict) and src.get('source') == 'git-subdir':
                self.assertRegex(src['url'], r'^https://github\.com/[\w.-]+/[\w.-]+\.git$', p['name'])

if __name__ == '__main__':
    unittest.main()
