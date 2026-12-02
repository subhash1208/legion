import copy, json, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import plugin_pins  # noqa: E402

A, B = 'a' * 40, 'b' * 40
DATA = {'plugins': [
    {'name': 'legion', 'source': './'},
    {'name': 'x', 'source': {'source': 'github', 'repo': 'o/x', 'sha': A}},
    {'name': 'y', 'source': {'source': 'git-subdir', 'url': 'o/mono', 'path': 'p/y', 'sha': A}}]}


class PluginPinsTest(unittest.TestCase):
    def test_check_lists_pin_head_and_compare_url(self):
        out = plugin_pins.check(DATA, head=lambda repo: A if repo == 'o/x' else B)
        self.assertEqual(len(out), 2)
        self.assertIn('x: o/x', out[0]); self.assertIn('up to date', out[0])
        self.assertIn(f'https://github.com/o/mono/compare/{A}...{B}', out[1])

    def test_check_survives_lookup_failure(self):
        def boom(repo): raise OSError('offline')
        self.assertIn('unknown', plugin_pins.check(DATA, head=boom)[0])

    def test_bump_changes_only_that_plugin(self):
        d = copy.deepcopy(DATA)
        plugin_pins.bump(d, 'y', B)
        self.assertEqual((d['plugins'][2]['source']['sha'], d['plugins'][1]['source']['sha']), (B, A))

    def test_bump_rejects_bad_sha_and_unknown_plugin(self):
        for name, sha in (('x', 'abc'), ('x', 'A' * 40), ('x', B + '0'), ('nope', B)):
            with self.assertRaises(ValueError): plugin_pins.bump(copy.deepcopy(DATA), name, sha)

    def test_real_marketplace_checks(self):
        data = json.loads(plugin_pins.MARKETPLACE.read_text(encoding='utf-8'))
        self.assertEqual(len(plugin_pins.check(data, head=lambda r: B)), 4)


if __name__ == '__main__':
    unittest.main()
