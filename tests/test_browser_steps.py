"""The steps file of `solis browser check`: every action's good and bad forms, and the file-level limits."""
import json, os, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402

from engine import browser_steps  # noqa: E402

GOOD = ([{'click': '#add'}, {'click': 'text=Add expense'}, {'fill': '#name', 'value': 'Coffee'}, {'fill': '#name', 'value': ''},
         {'fill': '#name', 'value': '   '}, {'fill': '#a', 'value': 'x' * 500}, {'choose': '#cat', 'value': 'Food'},
         {'see': 'Total: 12.50'}, {'see': 'x' * 500}, {'not_see': 'Error'}, {'value': '#name', 'is': ''},
         {'reload': True}, {'size': [360, 740]}, {'size': [200, 2000]}, {'new_tab': True}, {'tab': 1}, {'tab': 60},
         {'dialog': 'accept'}, {'dialog': 'dismiss'}, {'storage': 'rows', 'value': '{bad'}, {'storage': 'rows', 'value': ''},
         {'shot': 'home-1'}, {'shot': 'a.b_c'}] + [{'press': key} for key in browser_steps.PRESS_KEYS])
BAD = [
    {}, {'click': ''}, {'click': '   '}, {'click': 5}, {'click': None}, {'click': '#a', 'press': 'Tab'}, {'click': '#a', 'extra': 1},
    {'fill': '#a'}, {'fill': '#a', 'value': 5}, {'fill': '#a', 'value': 'x' * 501}, {'fill': '', 'value': 'x'}, {'value': '#a'},
    {'press': 'F5'}, {'press': 'tab'}, {'press': True}, {'reload': False}, {'reload': 'yes'}, {'new_tab': 1},
    {'size': [100, 740]}, {'size': [360, 2001]}, {'size': [360]}, {'size': [360, 740, 1]}, {'size': ['360', 740]},
    {'size': [True, 740]}, {'size': 360}, {'tab': 0}, {'tab': '1'}, {'tab': True}, {'tab': -1},
    {'dialog': 'ok'}, {'dialog': True}, {'shot': '../x'}, {'shot': 'a/b'}, {'shot': ''}, {'shot': 'x' * 61}, {'shot': 5},
    {'see': ''}, {'see': '   '}, {'see': 'x' * 501}, {'not_see': ''}, {'see': 5}, {'value': '#a', 'is': 5},
    {'storage': 'rows', 'value': 5}, {'storage': 'rows', 'value': 'x' * 501}, {'storage': 5, 'value': 'x'},
    {'click': '#a', 'see': 'x'}, 'click #add', 5, None, ['click', '#a'],
]


class Steps(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'project'
        self.root.mkdir()

    def write(self, content, name='steps.json'):
        """Write the steps file inside the project; returns its name."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode('utf-8'))
        return name

    def load_text(self, content):
        return browser_steps.load(self.write(content), self.root)

    def test_every_good_form_loads_with_its_action(self):
        for step in GOOD:
            with self.subTest(step=step):
                (loaded,) = self.load_text(json.dumps([step]))
                self.assertEqual(loaded['do'], next(iter(step)))

    def test_good_forms_cover_every_action(self):
        self.assertEqual({step['do'] for step in self.load_text(json.dumps(GOOD))}, set(browser_steps.SHAPES))

    def test_fill_and_storage_keep_their_text_and_empty_value(self):
        fill, clear = self.load_text(json.dumps([{'fill': '#name', 'value': 'Coffee'}, {'fill': '#name', 'value': ''}]))
        self.assertEqual((fill['arg'], fill['extra']), ('#name', 'Coffee'))
        self.assertEqual(clear['extra'], '')
        (storage,) = self.load_text(json.dumps([{'storage': 'rows', 'value': ''}]))
        self.assertEqual((storage['arg'], storage['extra']), ('rows', ''))

    def test_every_bad_form_is_refused_with_its_step_number(self):
        for step in BAD:
            with self.subTest(step=step):
                with self.assertRaises(ValueError) as ctx:
                    self.load_text(json.dumps([{'click': '#ok'}, step]))
                self.assertIn('step 2', str(ctx.exception))

    def test_two_actions_in_one_object_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'exactly one action'):
            self.load_text(json.dumps([{'click': '#a', 'press': 'Tab'}]))

    def test_step_count_limit_is_60(self):
        self.assertEqual(len(self.load_text(json.dumps([{'click': '#a'}] * 60))), 60)
        with self.assertRaisesRegex(ValueError, 'more than 60'):
            self.load_text(json.dumps([{'click': '#a'}] * 61))

    def test_not_a_list_is_refused(self):
        for content in ('{"click": "#a"}', '"click"', '42', 'null', '[]'):
            with self.subTest(content=content), self.assertRaisesRegex(ValueError, 'JSON list'):
                self.load_text(content)

    def test_bad_json_is_refused_in_plain_words(self):
        for content in ('{bad', '[{"click": "#a"}', '', b'[{"click": "\xff#a"}]'):
            with self.subTest(content=content), self.assertRaises(ValueError):
                self.load_text(content)
        with self.assertRaisesRegex(ValueError, 'could not be read'):
            self.load_text(b'[{"click": "\xff#a"}]')

    def test_utf8_bom_is_accepted(self):
        (loaded,) = self.load_text(b'\xef\xbb\xbf' + b'[{"click": "#a"}]')
        self.assertEqual(loaded['arg'], '#a')

    def test_file_outside_project_is_refused(self):
        outside = Path(self.tmp.name) / 'steps.json'
        outside.write_text('[{"click": "#a"}]', encoding='utf-8')
        for path in ('../steps.json', 'sub/../../steps.json', str(outside)):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'inside the project folder'):
                browser_steps.load(path, self.root)

    def test_link_to_file_outside_project_is_refused(self):
        outside = Path(self.tmp.name) / 'steps.json'
        outside.write_text('[{"click": "#a"}]', encoding='utf-8')
        try:
            os.symlink(outside, self.root / 'linked.json')
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'cannot create a link here ({exc.__class__.__name__})')
        with self.assertRaisesRegex(ValueError, 'inside the project folder'):
            browser_steps.load('linked.json', self.root)

    def test_file_inside_dot_solis_folder_is_accepted(self):
        name = '.solis/construction/code-generation/browser-steps.json'
        self.assertEqual(len(browser_steps.load(self.write('[{"click": "#a"}]', name), self.root)), 1)

    def test_missing_file_or_folder_is_refused_plainly(self):
        (self.root / 'folder.json').mkdir()
        for path in ('no-such.json', 'folder.json'):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'could not be read'):
                browser_steps.load(path, self.root)

    def test_size_limit_is_200_kb_exactly(self):
        base = '[{"click": "#a"}' + ']'
        at_limit = base[:-1] + ' ' * (browser_steps.MAX_BYTES - len(base)) + ']'
        self.assertEqual(len(self.load_text(at_limit)), 1)
        with self.assertRaisesRegex(ValueError, 'larger than 200 KB'):
            self.load_text(at_limit[:-1] + ' ]')

    def test_deeply_nested_file_is_refused_plainly(self):
        with self.assertRaises(ValueError):
            self.load_text('[' * 100000 + ']' * 100000)


if __name__ == '__main__':
    unittest.main()
