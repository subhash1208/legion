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
        for name in ('solis-full', 'legion', 'legion-full'):
            self.assertEqual(sources[name], {'source': 'git-subdir', 'url': 'https://github.com/subhash1208/legion-solis.git',
                                             'path': f'bundles/{name}', 'ref': 'main'})
            self.assertTrue((ROOT / sources[name]['path'] / '.claude-plugin' / 'plugin.json').is_file())
        self.assertFalse([n for n, s in sources.items() if isinstance(s, str)])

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
