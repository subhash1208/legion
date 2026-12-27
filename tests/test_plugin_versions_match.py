"""B5: the two plugin manifests (the plugin and its one bundle) carry one version; every bundle folder is in the plugin list."""
import json, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ('.claude-plugin/plugin.json', 'bundles/solis-full/.claude-plugin/plugin.json')


def unlisted_bundles(root: Path) -> list[str]:
    """Sources under bundles/ that the plugin list does not name, as './bundles/<folder>'."""
    listed = {p['source'] for p in json.loads((root / '.claude-plugin' / 'marketplace.json').read_text(encoding='utf-8'))['plugins']
              if isinstance(p['source'], str)}
    folders = {f'./bundles/{d.name}' for d in (root / 'bundles').iterdir() if d.is_dir()}
    return sorted(folders - listed)


class TwoVersions(unittest.TestCase):
    def test_both_manifests_exist(self):
        missing = [m for m in MANIFESTS if not (ROOT / m).is_file()]
        self.assertEqual(missing, [])

    def test_both_manifests_carry_the_same_version(self):
        versions = {}
        for rel in MANIFESTS:
            with self.subTest(manifest=rel):
                versions[rel] = json.loads((ROOT / rel).read_text(encoding='utf-8')).get('version')
        self.assertEqual(len(set(versions.values())), 1, versions)

    def test_every_bundle_folder_has_an_entry_in_the_plugin_list(self):
        self.assertEqual(unlisted_bundles(ROOT), [])

    def test_bundle_folder_missing_from_the_list_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.claude-plugin').mkdir()
            (root / '.claude-plugin' / 'marketplace.json').write_text(
                json.dumps({'plugins': [{'name': 'solis-full', 'source': './bundles/solis-full'}]}), encoding='utf-8')
            (root / 'bundles' / 'solis-full').mkdir(parents=True)
            (root / 'bundles' / 'extra').mkdir()
            (root / 'bundles' / 'README.txt').write_text('not a folder\n', encoding='utf-8')
            self.assertEqual(unlisted_bundles(root), ['./bundles/extra'])


if __name__ == '__main__':
    unittest.main()
