import json, re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = re.compile(r'^python "\$\{CLAUDE_PLUGIN_ROOT\}/hooks/([a-z-]+\.py)"$')


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf-8'))


def commands():
    return [h['command'] for groups in load('hooks/hooks.json')['hooks'].values()
            for group in groups for h in group['hooks']]


class PluginTest(unittest.TestCase):
    def test_manifest(self):
        m = load('.claude-plugin/plugin.json')
        self.assertEqual((m['name'], m['license'], m['version']), ('legion', 'GPL-3.0-only', '0.0.1'))

    def test_marketplace_lists_plugin(self):
        plugins = load('.claude-plugin/marketplace.json')['plugins']
        self.assertTrue([p for p in plugins if p['name'] == 'legion' and p['source'] == './'])

    def test_hook_commands_braced_and_quoted(self):
        cmds = commands()
        self.assertTrue(cmds)
        self.assertEqual([c for c in cmds if not COMMAND.match(c)], [])

    @unittest.expectedFailure  # passes once Task 8 has added every hook script
    def test_hook_scripts_exist(self):
        missing = {COMMAND.match(c).group(1) for c in commands()} - {p.name for p in (ROOT / 'hooks').glob('*.py')}
        self.assertEqual(missing, set())


if __name__ == '__main__':
    unittest.main()
