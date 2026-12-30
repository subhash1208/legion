"""Solis compares versions as numbers: 0.10.0 is newer than 0.9.4 in the update check and in the agents' version check."""
import json, tempfile, unittest
from pathlib import Path

from installer import routing_apply as ra
from installer import update_check as uc

AGENT = '---\nname: {n}\ndescription: "the {n}"\nmodel: claude-haiku-5-5\neffort: medium\ntools: Read\n---\n\nBody of {n}.\n'


class VersionOrder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def plugin(self, version):
        plugin = self.root / 'plugin'
        (plugin / '.claude-plugin').mkdir(parents=True, exist_ok=True)
        (plugin / 'installer' / 'data').mkdir(parents=True, exist_ok=True)
        (plugin / 'agent-templates').mkdir(exist_ok=True)
        (plugin / '.claude-plugin' / 'plugin.json').write_text(json.dumps({'name': 'solis', 'version': version}), encoding='utf-8')
        (plugin / 'installer' / 'data' / 'plugins.json').write_text(json.dumps({'solis_source': 'subhash1208/legion-solis'}), encoding='utf-8')
        (plugin / 'agent-templates' / 'reviewer.md').write_text(AGENT.format(n='reviewer'), encoding='utf-8')
        return plugin

    def test_0_10_0_is_newer_than_0_9_4_in_update_check_and_agents_check(self):
        said = uc.check(self.plugin('0.9.4'), self.root / 'solis-a', {}, now=1e6, fetch=lambda url: '{"version": "0.10.0"}')
        self.assertEqual(len(said), 1, said)
        self.assertIn('Solis 0.10.0 is out (you have 0.9.4)', said[0])
        quiet = uc.check(self.plugin('0.10.0'), self.root / 'solis-b', {}, now=1e6, fetch=lambda url: '{"version": "0.9.4"}')
        self.assertEqual(quiet, [])
        claude, solis = self.root / 'claude', self.root / 'solis-c'
        self.assertNotIn(ra.OLDER, ra.apply(self.plugin('0.10.0'), claude, solis, 'max'))
        agent = (claude / 'agents' / 'solis-reviewer.md').read_bytes()
        self.assertIn(b'version=0.10.0', agent)
        self.assertEqual(ra.apply(self.plugin('0.9.4'), claude, solis, 'max'), [ra.OLDER])
        self.assertEqual((claude / 'agents' / 'solis-reviewer.md').read_bytes(), agent)


if __name__ == '__main__':
    unittest.main()
