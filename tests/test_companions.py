import json, tempfile, unittest
from pathlib import Path

from installer import companions

ROOT = Path(__file__).resolve().parents[1]
ALL = ['ponytail@legion', 'property-based-testing@legion', 'mutation-testing@legion']


class CompanionsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='solis-companions-')
        self.addCleanup(tmp.cleanup)
        self.claude, self.solis = Path(tmp.name) / 'claude', Path(tmp.name) / 'solis'
        (self.claude / 'plugins').mkdir(parents=True)
        self.solis.mkdir()

    def installed(self, *ids):
        data = {'version': 2, 'plugins': {i: [{'scope': 'user'}] for i in ids}}
        (self.claude / 'plugins' / 'installed_plugins.json').write_text(json.dumps(data), encoding='utf-8')

    def check(self):
        return companions.check(ROOT, self.claude, self.solis)

    def test_all_there_says_nothing(self):
        self.installed('solis@legion', *ALL)
        self.assertEqual(self.check(), [])

    def test_missing_ones_are_named_with_their_commands_once(self):
        self.installed('solis@legion', 'mutation-testing@legion')
        line, = self.check()
        self.assertIn('missing: ponytail, property-based-testing.', line)
        self.assertIn('claude plugin install ponytail@legion, then claude plugin install property-based-testing@legion.', line)
        self.assertNotIn('mutation-testing', line)
        self.assertEqual(self.check(), [])

    def test_said_again_after_it_came_back_and_went(self):
        self.installed('solis@legion', *ALL[1:])
        self.assertTrue(self.check())
        self.installed('solis@legion', *ALL)
        self.assertEqual(self.check(), [])
        self.installed('solis@legion', *ALL[1:])
        self.assertTrue(self.check())

    def test_same_plugin_from_another_marketplace_counts(self):
        self.installed('solis@legion', 'ponytail@ponytail', *ALL[1:])
        self.assertEqual(self.check(), [])

    def test_silent_when_solis_is_not_in_the_list(self):
        self.installed('context7@claude-plugins-official')  # a synced copy or --plugin-dir
        self.assertEqual(self.check(), [])

    def test_unreadable_list_or_home_is_silent(self):
        self.assertEqual(self.check(), [])
        for text in ('{bad', '[]', '{"plugins": []}'):
            (self.claude / 'plugins' / 'installed_plugins.json').write_text(text, encoding='utf-8')
            self.assertEqual(self.check(), [], text)

    def test_old_copy_line_comes_when_plugins_json_cannot_be_read_and_is_said_once(self):  # item 8
        self.installed('solis@legion')
        synced = self.claude / 'plugins' / 'synced' / 'abc' / 'legion' / '.claude-plugin'
        synced.mkdir(parents=True)
        (synced / 'plugin.json').write_text('{"version": "0.8.1"}', encoding='utf-8')
        empty = tempfile.TemporaryDirectory()  # no installer/data/plugins.json here
        self.addCleanup(empty.cleanup)
        no_root = Path(empty.name)
        self.assertEqual(companions.check(no_root, self.claude, self.solis), [companions.OLD_COPY])
        self.assertEqual(companions.check(no_root, self.claude, self.solis), [])

    def test_damaged_memory_file_is_replaced(self):
        self.installed('solis@legion', *ALL[1:])
        (self.solis / 'companions.json').write_text('[]', encoding='utf-8')
        self.assertTrue(self.check())
        self.assertEqual(self.check(), [])


if __name__ == '__main__':
    unittest.main()
