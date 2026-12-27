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


class Listing(Runner):
    def __init__(self, out): self.out = out
    def run(self, argv, **kw): return Result(0, self.out, '')


class ClaudeCliTests(unittest.TestCase):
    def test_marketplace_sources_reads_each_kind(self):
        # real list --json shapes: github has repo, a local folder has path (seen live), git has url
        out = ('[{"name": "a", "source": "github", "repo": "o/r"},'
               ' {"name": "b", "source": "directory", "path": "D:\\\\x\\\\solis"},'
               ' {"name": "c", "source": "git", "url": "https://h/o/r.git"}]')
        self.assertEqual(ClaudeCli(Listing(out)).marketplace_sources(),
                         {'a': 'o/r', 'b': r'D:\x\solis', 'c': 'https://h/o/r.git'})

    def test_marketplace_names_parsed(self):
        self.assertEqual(ClaudeCli(FakeClaude(marketplaces=['a', 'b'])).marketplace_names(), {'a', 'b'})

    def test_marketplace_sources_parsed(self):
        cli = ClaudeCli(FakeClaude(marketplaces=['a', 'legion'], sources={'a': 'o/r'}))
        self.assertEqual(cli.marketplace_sources(), {'a': 'o/r', 'legion': 'subhash1208/legion-marketplace#main'})
        self.assertEqual(ClaudeCli(FakeClaude(marketplaces=['a'], garbage=True)).marketplace_sources(), {})
        self.assertEqual(ClaudeCli(Missing()).marketplace_sources(), {})

    def test_marketplace_sources_adds_ref_only_when_listed(self):
        out = ('[{"name": "legion", "source": "github", "repo": "subhash1208/legion", "ref": "main"},'
               ' {"name": "a", "source": "github", "repo": "o/r", "ref": ""}]')
        self.assertEqual(ClaudeCli(Listing(out)).marketplace_sources(), {'legion': 'subhash1208/legion#main', 'a': 'o/r'})

    def test_marketplace_sources_shows_ref_pinned_with_fake_claude(self):
        cli = ClaudeCli(FakeClaude(marketplaces=['legion'], refs={'legion': 'main'}))
        self.assertEqual(cli.marketplace_sources(), {'legion': 'subhash1208/legion-marketplace#main'})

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
        # the name comes before -e: -e takes several values and would swallow a name after it (seen live)
        self.assertEqual(fake.mutations[-1], ['claude', 'mcp', 'add', '--scope', 'user', 'memory', '-e',
                                              'MEMORY_FILE_PATH=/h/m.jsonl', '--', 'node', '/x/index.js'])
        self.assertTrue(cli.mcp_exists('memory'))
        self.assertFalse(cli.mcp_exists('other'))

    def test_mcp_add_keeps_paths_with_spaces_as_one_arg(self):
        fake = FakeClaude()
        p = 'D:/data/First Last/.solis/mcp/x.js'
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

    def test_install_path_found_by_plugin_id(self):
        out = ('[{"id": "ponytail@ponytail", "installPath": "/x/p"},'
               ' {"id": "solis@legion", "installPath": "C:\\\\cache\\\\solis\\\\0.1.1"}]')
        self.assertEqual(ClaudeCli(Listing(out)).install_path('solis@legion'), r'C:\cache\solis\0.1.1')

    def test_install_path_missing_id_is_none(self):
        self.assertIsNone(ClaudeCli(Listing('[{"id": "x@y", "installPath": "/p"}]')).install_path('solis@legion'))

    def test_install_path_unreadable_output_is_none(self):
        for out in ('not json', '{"a": 1}', '[{"id": "solis@legion"}]', '[1, 2]', 'null'):
            with self.subTest(out=out):
                self.assertIsNone(ClaudeCli(Listing(out)).install_path('solis@legion'))

    def test_install_path_nonzero_exit_is_none(self):
        class Failing(Runner):
            def run(self, argv, **kw): return Result(1, '[{"id": "solis@legion", "installPath": "/p"}]', '')
        self.assertIsNone(ClaudeCli(Failing()).install_path('solis@legion'))
        self.assertIsNone(ClaudeCli(Missing()).install_path('solis@legion'))

    def test_plugin_uninstall_argv_and_removes_it(self):
        fake = FakeClaude(plugins=['solis@legion'])
        self.assertEqual(ClaudeCli(fake).plugin_uninstall('solis@legion').code, 0)
        self.assertEqual(fake.mutations[-1], ['claude', 'plugin', 'uninstall', 'solis@legion', '--scope', 'user'])
        self.assertEqual(ClaudeCli(fake).plugin_ids(), set())

    def test_plugin_uninstall_failure_is_a_result(self):
        fake = FakeClaude(plugins=['x@m'], fail={('claude', 'plugin', 'uninstall')})
        self.assertNotEqual(ClaudeCli(fake).plugin_uninstall('x@m').code, 0)
        self.assertEqual(ClaudeCli(fake).plugin_ids(), {'x@m'})

    def test_marketplace_remove_argv_and_removes_it(self):
        fake = FakeClaude(marketplaces=['legion'])
        self.assertEqual(ClaudeCli(fake).marketplace_remove('legion').code, 0)
        self.assertEqual(fake.mutations[-1], ['claude', 'plugin', 'marketplace', 'remove', 'legion'])
        self.assertEqual(ClaudeCli(fake).marketplace_names(), set())

    def test_mcp_remove_argv_and_removes_it(self):
        fake = FakeClaude(mcps=['memory'])
        self.assertEqual(ClaudeCli(fake).mcp_remove('memory').code, 0)
        self.assertEqual(fake.mutations[-1], ['claude', 'mcp', 'remove', 'memory', '--scope', 'user'])
        self.assertFalse(ClaudeCli(fake).mcp_exists('memory'))

    def test_mcp_details_shows_the_command_it_runs(self):
        fake = FakeClaude(mcps=['memory'], commands={'memory': 'node C:/Solis/mcp/index.js'})
        self.assertIn('C:/Solis/mcp/index.js', ClaudeCli(fake).mcp_details('memory'))

    def test_mcp_details_unknown_or_failed_is_empty(self):
        self.assertEqual(ClaudeCli(FakeClaude()).mcp_details('nope'), '')
        self.assertEqual(ClaudeCli(Missing()).mcp_details('memory'), '')

    def test_marketplace_names_failed_or_unreadable_list_is_empty_set(self):
        class Failing(Runner):
            def run(self, argv, **kw): return Result(1, '[{"name": "solis"}]', '')
        for cli in (ClaudeCli(Missing()), ClaudeCli(Failing()), ClaudeCli(Listing('not json'))):
            with self.subTest(cli=cli):
                names = cli.marketplace_names()
                self.assertIsInstance(names, set)
                self.assertEqual(names, set())

    def test_marketplace_names_or_none_is_none_when_list_fails_or_is_unreadable(self):
        class Failing(Runner):
            def run(self, argv, **kw): return Result(1, '[{"name": "solis"}]', '')
        for cli in (ClaudeCli(Missing()), ClaudeCli(Failing()), ClaudeCli(Listing('not json')),
                    ClaudeCli(Listing('{"a": 1}')), ClaudeCli(Listing('null')), ClaudeCli(Listing('[1]')),
                    ClaudeCli(Listing('[{"other": 1}]'))):
            with self.subTest(cli=cli):
                self.assertIsNone(cli.marketplace_names_or_none())

    def test_marketplace_names_or_none_lists_names_and_empty_list_is_empty_set(self):
        self.assertEqual(ClaudeCli(Listing('[{"name": "legion"}, {"name": "a"}]')).marketplace_names_or_none(), {'legion', 'a'})
        self.assertEqual(ClaudeCli(Listing('[]')).marketplace_names_or_none(), set())

    def test_available(self):
        self.assertTrue(ClaudeCli(FakeClaude()).available())

    def test_missing_claude_is_unavailable(self):
        self.assertFalse(ClaudeCli(Missing()).available())


if __name__ == '__main__':
    unittest.main()
