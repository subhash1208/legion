"""The install record (installed.json): read, note and merge rules. Temp folders only."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from installer import receipt  # noqa: E402


class ReceiptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'legion'
        self.file = self.home / 'installed.json'

    def write(self, text):
        self.home.mkdir(parents=True, exist_ok=True)
        self.file.write_text(text, encoding='utf-8')

    def test_read_missing_damaged_and_wrong_version_are_none(self):
        self.assertIsNone(receipt.read(self.home))
        for text in ('not json', '[]', '{"version": 2}', '"text"', '{}'):
            with self.subTest(text=text), self.assertLogs('installer.receipt', level='WARNING'):
                self.write(text)
                self.assertIsNone(receipt.read(self.home))

    def test_read_boolean_version_is_none(self):  # True == 1 in Python, but JSON true is not version 1
        self.write('{"version": true}')
        with self.assertLogs('installer.receipt', level='WARNING'):
            self.assertIsNone(receipt.read(self.home))

    def test_read_a_folder_in_place_of_the_file_is_none(self):
        self.file.mkdir(parents=True)
        with self.assertLogs('installer.receipt', level='WARNING'):
            self.assertIsNone(receipt.read(self.home))

    def test_read_accepts_a_bom(self):
        self.home.mkdir(parents=True)
        self.file.write_bytes(b'\xef\xbb\xbf{"version": 1, "fork_env": true}')
        self.assertEqual(receipt.read(self.home), {'version': 1, 'fork_env': True})

    def test_note_creates_and_merges(self):
        self.assertTrue(receipt.note(self.home, floor_rules=['a']))
        self.assertTrue(receipt.note(self.home, floor_rules=['a', 'b'], fork_env=True))
        self.assertEqual(json.loads(self.file.read_text(encoding='utf-8')),
                         {'version': 1, 'floor_rules': ['a', 'b'], 'fork_env': True})

    def test_note_writes_nothing_when_text_is_unchanged(self):
        receipt.note(self.home, floor_rules=['a'])
        stamp = self.file.stat().st_mtime_ns
        self.assertFalse(receipt.note(self.home, floor_rules=['a']))
        self.assertEqual(self.file.stat().st_mtime_ns, stamp)

    def test_note_leaves_no_temp_file(self):
        receipt.note(self.home, floor_rules=['a'])
        self.assertEqual([p.name for p in self.home.iterdir()], ['installed.json'])

    def test_first_before_wins(self):
        receipt.note(self.home, security={'permissions.defaultMode': {'absent': True}})
        receipt.note(self.home, security={'permissions.defaultMode': {'before': 'auto'}})
        self.assertEqual(receipt.read(self.home)['security'], {'permissions.defaultMode': {'absent': True}})

    def test_first_before_value_kept_over_later_value(self):
        receipt.note(self.home, security={'permissions.defaultMode': {'before': 'auto'}})
        receipt.note(self.home, security={'permissions.defaultMode': {'before': 'plan'}, 'sandbox.enabled': {'absent': True}})
        self.assertEqual(receipt.read(self.home)['security'],
                         {'permissions.defaultMode': {'before': 'auto'}, 'sandbox.enabled': {'absent': True}})

    def test_bool_true_sticks(self):
        receipt.note(self.home, fork_env=True)
        receipt.note(self.home, fork_env=False)
        self.assertIs(receipt.read(self.home)['fork_env'], True)

    def test_lists_keep_order_and_skip_duplicates(self):
        receipt.note(self.home, backup=['x', 'y'])
        receipt.note(self.home, backup=['y', 'z', 'x'])
        self.assertEqual(receipt.read(self.home)['backup'], ['x', 'y', 'z'])

    def test_list_items_given_twice_in_one_note_are_written_once(self):
        receipt.note(self.home, backup=['z', 'z'])
        self.assertEqual(receipt.read(self.home)['backup'], ['z'])

    def test_different_types_keep_the_value_already_written(self):
        receipt.note(self.home, auto_update=True)
        receipt.note(self.home, auto_update=['not', 'a', 'bool'])
        self.assertIs(receipt.read(self.home)['auto_update'], True)

    def test_nested_dicts_merge_per_key(self):
        receipt.note(self.home, project_security={'p1': {'permissions.x': {'absent': True}}})
        receipt.note(self.home, project_security={'p2': {'sandbox.y': {'before': 1}}})
        self.assertEqual(receipt.read(self.home)['project_security'],
                         {'p1': {'permissions.x': {'absent': True}}, 'p2': {'sandbox.y': {'before': 1}}})

    def test_note_skips_empty_parts(self):
        receipt.note(self.home, floor_rules=[], fork_env=None, plugins={}, mcp=['memory'])
        self.assertEqual(receipt.read(self.home), {'version': 1, 'mcp': ['memory']})
        self.assertFalse(receipt.note(self.home, floor_rules=[], fork_env=None))
        self.assertEqual(receipt.read(self.home), {'version': 1, 'mcp': ['memory']})

    def test_note_replaces_damaged_record(self):
        self.write('not json')
        with self.assertLogs('installer.receipt', level='WARNING'):
            self.assertTrue(receipt.note(self.home, mcp=['memory']))
        self.assertEqual(receipt.read(self.home), {'version': 1, 'mcp': ['memory']})

    def test_note_never_raises_when_home_is_a_file(self):
        self.home.write_text('x', encoding='utf-8')
        with self.assertLogs('installer.receipt', level='WARNING'):
            self.assertIs(receipt.note(self.home, mcp=['memory']), False)

    def test_note_never_raises_on_a_value_json_cannot_write(self):
        with self.assertLogs('installer.receipt', level='WARNING'):
            self.assertIs(receipt.note(self.home, mcp={'a'}), False)
        self.assertFalse(self.file.exists())


if __name__ == '__main__':
    unittest.main()
