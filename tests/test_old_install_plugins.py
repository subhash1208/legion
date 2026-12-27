"""B3 and B4: an old legion plugin left installed is never updated or removed; a same-name note only when Solis itself is not installed."""
import unittest

from fake_claude import FakeClaude
from installer.steps import Status
from test_plugins_step import go

OLD = ('legion@legion', 'legion-full@legion')
UPDATE = ['claude', 'plugin', 'update']
UNINSTALL = ['claude', 'plugin', 'uninstall']


def calls_with(f, prefix):
    return [c for c in f.calls if c[:len(prefix)] == prefix]


class OldPluginsLeftAlone(unittest.TestCase):
    def test_each_old_plugin_still_installed_gets_no_update_and_no_uninstall(self):
        for old in OLD:
            with self.subTest(old=old):
                f = FakeClaude(plugins=['solis@legion', old], marketplaces=['legion'])
                o, _ = go(f)
                self.assertEqual(calls_with(f, UPDATE), [])
                self.assertEqual(calls_with(f, UNINSTALL), [])
                self.assertIn(old, f.plugins)
                self.assertNotEqual(o.status, Status.FAILED)

    def test_old_plugin_adds_no_word_to_the_message(self):
        for old in OLD:
            with self.subTest(old=old):
                with_old, _ = go(FakeClaude(plugins=['solis@legion', old], marketplaces=['legion']))
                without, _ = go(FakeClaude(plugins=['solis@legion'], marketplaces=['legion']))
                self.assertEqual((with_old.status, with_old.message), (without.status, without.message))

    def test_fresh_solis_install_beside_an_old_plugin_leaves_the_old_one_alone(self):
        f = FakeClaude(plugins=['legion@legion'], marketplaces=['legion'])
        o, _ = go(f)
        self.assertIn('solis@legion', f.plugins)
        self.assertIn('legion@legion', f.plugins)
        self.assertEqual(calls_with(f, UPDATE), [])
        self.assertEqual(calls_with(f, UNINSTALL), [])
        self.assertNotEqual(o.status, Status.FAILED)

    def test_old_plugin_update_failure_is_never_tried_so_no_note_appears(self):
        f = FakeClaude(plugins=['solis@legion', 'legion@legion'], marketplaces=['legion'],
                       fail=[(*UPDATE, 'legion@legion')])
        o, _ = go(f)
        self.assertEqual(calls_with(f, UPDATE), [])
        self.assertNotEqual(o.status, Status.FAILED)
        self.assertNotIn('could not be updated', o.message)

    def test_solis_install_failure_still_removes_nothing(self):
        f = FakeClaude(plugins=['legion@legion'], marketplaces=['legion'], fail=[('claude', 'plugin', 'install', 'solis@legion')])
        o, _ = go(f)
        self.assertEqual(o.status, Status.FAILED)
        self.assertEqual(calls_with(f, UPDATE), [])
        self.assertEqual(calls_with(f, UNINSTALL), [])
        self.assertIn('legion@legion', f.plugins)


class SameNameNote(unittest.TestCase):
    def note(self, plugins):
        o, _ = go(FakeClaude(plugins=plugins, marketplaces=['legion']))
        return o.message

    def test_solis_from_claude_ai_only_gets_the_already_installed_note(self):
        self.assertIn('solis: already installed from your claude.ai account; left as it is.', self.note(['solis@synced']))

    def test_solis_installed_itself_gets_no_same_name_note(self):
        self.assertNotIn('left as it is', self.note(['solis@legion', 'solis@synced']))


if __name__ == '__main__':
    unittest.main()
