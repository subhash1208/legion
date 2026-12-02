import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from fake_claude import FakeClaude
from installer.claude_cli import ClaudeCli
from installer.runner import Result, Runner


class Missing(Runner):
    def run(self, argv, **kw):
        return Result(127, '', 'claude not found')


class ClaudeCliTests(unittest.TestCase):
    def test_marketplace_names_parsed(self):
        self.assertEqual(ClaudeCli(FakeClaude(marketplaces=['a', 'b'])).marketplace_names(), {'a', 'b'})

    def test_marketplace_sources_parsed(self):
        cli = ClaudeCli(FakeClaude(marketplaces=['a', 'legion'], sources={'a': 'o/r'}))
        self.assertEqual(cli.marketplace_sources(), {'a': 'o/r', 'legion': 'subhash1208/legion'})
        self.assertEqual(ClaudeCli(FakeClaude(marketplaces=['a'], garbage=True)).marketplace_sources(), {})
        self.assertEqual(ClaudeCli(Missing()).marketplace_sources(), {})

    def test_plugin_ids_parsed(self):
        self.assertEqual(ClaudeCli(FakeClaude(plugins=['x@m'])).plugin_ids(), {'x@m'})

    def test_malformed_json_gives_empty_set(self):
        cli = ClaudeCli(FakeClaude(plugins=['x@m'], marketplaces=['m'], garbage=True))
        self.assertEqual(cli.plugin_ids(), set())
        self.assertEqual(cli.marketplace_names(), set())

    def test_failed_list_gives_empty_set(self):
        self.assertEqual(ClaudeCli(Missing()).plugin_ids(), set())

    def test_plugin_install_argv(self):
        fake = FakeClaude()
        ClaudeCli(fake).plugin_install('ponytail@ponytail')
        self.assertEqual(fake.mutations[-1], ['claude', 'plugin', 'install', 'ponytail@ponytail', '--scope', 'user'])
        self.assertIn('ponytail@ponytail', ClaudeCli(fake).plugin_ids())

    def test_marketplace_add_argv(self):
        fake = FakeClaude()
        ClaudeCli(fake).marketplace_add('o/r')
        self.assertEqual(fake.mutations[-1], ['claude', 'plugin', 'marketplace', 'add', 'o/r', '--scope', 'user'])

    def test_mcp_add_always_user_scope_and_double_dash(self):
        fake = FakeClaude()
        cli = ClaudeCli(fake)
        cli.mcp_add('memory', 'node', ['/x/index.js'], {'MEMORY_FILE_PATH': '/h/m.jsonl'})
        self.assertEqual(fake.mutations[-1], ['claude', 'mcp', 'add', '--scope', 'user', '-e',
                                              'MEMORY_FILE_PATH=/h/m.jsonl', 'memory', '--', 'node', '/x/index.js'])
        self.assertTrue(cli.mcp_exists('memory'))
        self.assertFalse(cli.mcp_exists('other'))

    def test_mcp_add_keeps_paths_with_spaces_as_one_arg(self):
        fake = FakeClaude()
        p = 'D:/data/First Last/.legion/mcp/x.js'
        ClaudeCli(fake).mcp_add('s', 'node', [p], {})
        self.assertIn(p, fake.mutations[-1])

    def test_mcp_add_failure_is_a_result_not_an_exception(self):
        fake = FakeClaude(fail={('claude', 'mcp', 'add')})
        self.assertNotEqual(ClaudeCli(fake).mcp_add('s', 'node', [], {}).code, 0)

    def test_reads_are_not_mutations(self):
        fake = FakeClaude()
        cli = ClaudeCli(fake)
        cli.available(); cli.plugin_ids(); cli.marketplace_names(); cli.mcp_exists('x')
        self.assertEqual(fake.mutations, [])
        self.assertEqual(len(fake.calls), 4)

    def test_available(self):
        self.assertTrue(ClaudeCli(FakeClaude()).available())

    def test_missing_claude_is_unavailable(self):
        self.assertFalse(ClaudeCli(Missing()).available())


if __name__ == '__main__':
    unittest.main()
