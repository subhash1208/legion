"""Plugins step: same-source checks, and an install from someone's own repository. Solis's own addresses: test_move_address.py."""
import json, tempfile, unittest
from pathlib import Path

from fake_claude import FakeClaude
from installer import plugins
from installer.steps import Context, Options, Status
from installer.ui import Ui

FOLLOWS_DEFAULT = ("Your Solis install follows GitHub's default branch, not main. "
                   'To move it to main: solis uninstall, then run the installer again.')


class SameSourceTest(unittest.TestCase):
    def test_same_source_ignores_the_ref(self):
        self.assertTrue(plugins.same_source('subhash1208/legion#main', 'subhash1208/legion'))
        self.assertTrue(plugins.same_source('https://github.com/Subhash1208/Legion.git#main', 'subhash1208/legion'))
        self.assertTrue(plugins.same_source('o/r#dev', 'o/r#main'))

    def test_same_source_other_repo_is_different_even_with_ref(self):
        self.assertFalse(plugins.same_source('me/solis#main', 'subhash1208/legion'))


class OwnRepository(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.solis = Path(tmp.name) / 'claude', Path(tmp.name) / 'solis'
        self.home.mkdir()

    def step(self, fake, source):
        ui = Ui(False, False, out=lambda _: None, read=lambda q: self.fail('prompted: ' + q))
        env = {'CLAUDE_CONFIG_DIR': str(self.home), 'SOLIS_HOME': str(self.solis)}
        return plugins.step_plugins(Context(ui, fake, env, Options(marketplace_source=source)))

    def test_registered_without_a_branch_gets_one_note_and_stays(self):
        f = FakeClaude(marketplaces=['legion'], sources={'legion': 'me/fork'})
        o = self.step(f, 'me/fork#main')
        self.assertEqual(o.status, Status.DONE)
        self.assertIn(FOLLOWS_DEFAULT, o.message)
        self.assertNotIn('points to', o.message)
        self.assertNotIn('marketplace remove', o.message)
        self.assertFalse([m for m in f.mutations if m[:4] == ['claude', 'plugin', 'marketplace', 'add'] and 'me/fork' in m[4]])

    def test_saved_entry_without_a_branch_gets_it_before_the_marketplace_is_added(self):
        settings = self.home / 'settings.json'
        settings.write_text(json.dumps({'extraKnownMarketplaces': {'legion': {
            'source': {'source': 'github', 'repo': 'me/fork'}, 'autoUpdate': True}}}), encoding='utf-8')
        f = FakeClaude()
        self.step(f, 'me/fork#main')
        self.assertIn(['claude', 'plugin', 'marketplace', 'add', 'me/fork#main', '--scope', 'user'], f.mutations)
        self.assertEqual(json.loads(settings.read_text(encoding='utf-8'))['extraKnownMarketplaces']['legion'],
                         {'source': {'source': 'github', 'repo': 'me/fork', 'ref': 'main'}, 'autoUpdate': True})


if __name__ == '__main__':
    unittest.main()
