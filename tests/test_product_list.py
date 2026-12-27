"""The product list for its own repository names the same plugins as this one, each at a full address."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

from tools.product_list import product_list

ROOT = Path(__file__).resolve().parents[1]
OWN = json.loads((ROOT / '.claude-plugin' / 'marketplace.json').read_text(encoding='utf-8'))


class ProductList(unittest.TestCase):
    def test_same_marketplace_and_plugins_only_the_local_sources_differ(self):
        made = product_list()
        without_local = [{**p, 'source': None} if isinstance(p['source'], str) else p for p in OWN['plugins']]
        self.assertEqual({k: v for k, v in made.items() if k != 'plugins'}, {k: v for k, v in OWN.items() if k != 'plugins'})
        self.assertEqual([{**m, 'source': None} if o['source'] is None else m for m, o in zip(made['plugins'], without_local)], without_local)
        self.assertEqual(len(made['plugins']), len(OWN['plugins']))

    def test_plugins_that_live_here_get_the_code_address(self):
        sources = {p['name']: p['source'] for p in product_list()['plugins']}
        self.assertEqual(sources['solis'], {'source': 'github', 'repo': 'subhash1208/legion-solis', 'ref': 'main'})
        self.assertEqual(sources['solis-full'], {'source': 'git-subdir', 'url': 'https://github.com/subhash1208/legion-solis.git',
                                                 'path': 'bundles/solis-full', 'ref': 'main'})
        self.assertTrue((ROOT / 'bundles' / 'solis-full' / '.claude-plugin' / 'plugin.json').is_file())
        self.assertFalse([n for n, s in sources.items() if isinstance(s, str)])

    def test_written_list_has_no_old_plugin_names_and_keeps_the_renames_map(self):
        made = product_list()
        self.assertFalse({'legion', 'legion-full'} & {p['name'] for p in made['plugins']})
        self.assertEqual(made['renames'], {'legion': 'solis', 'legion-full': 'solis-full'})
        self.assertEqual(made['renames'], OWN['renames'])

    def test_renames_target_listed_plugins_and_old_names_are_gone(self):
        names = {p['name'] for p in OWN['plugins']}
        renames = OWN['renames']
        self.assertIn('legion', renames)
        self.assertIn('legion-full', renames)
        self.assertTrue(set(renames.values()) <= names)
        self.assertFalse(set(renames) & names)

    def test_command_writes_the_list_as_plain_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            made = Path(tmp) / 'marketplace.json'
            subprocess.run([sys.executable, str(ROOT / 'tools' / 'product_list.py'), str(made)], capture_output=True, check=True)
            self.assertEqual(json.loads(made.read_bytes().decode('utf-8')), product_list())
            self.assertNotIn(b'\r', made.read_bytes())

    def test_command_without_a_file_only_explains(self):
        r = subprocess.run([sys.executable, str(ROOT / 'tools' / 'product_list.py')], capture_output=True)
        self.assertEqual((r.returncode, r.stdout[:6]), (2, b'usage:'))


if __name__ == '__main__':
    unittest.main()
