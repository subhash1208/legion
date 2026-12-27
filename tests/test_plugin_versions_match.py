"""B5: the four plugin manifests (the plugin and its three bundles) carry one version. Compares them with each other only."""
import json, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ('.claude-plugin/plugin.json', 'bundles/solis-full/.claude-plugin/plugin.json',
             'bundles/legion/.claude-plugin/plugin.json', 'bundles/legion-full/.claude-plugin/plugin.json')


class FourVersions(unittest.TestCase):
    def test_all_four_manifests_exist(self):
        missing = [m for m in MANIFESTS if not (ROOT / m).is_file()]
        self.assertEqual(missing, [])

    def test_all_four_manifests_carry_the_same_version(self):
        versions = {}
        for rel in MANIFESTS:
            with self.subTest(manifest=rel):
                versions[rel] = json.loads((ROOT / rel).read_text(encoding='utf-8')).get('version')
        self.assertEqual(len(set(versions.values())), 1, versions)


if __name__ == '__main__':
    unittest.main()
