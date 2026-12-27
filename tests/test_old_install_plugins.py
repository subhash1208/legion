"""B3 and B4: an old legion plugin left installed is updated, never removed; a same-name note only when Solis itself is not installed."""
import unittest

from fake_claude import FakeClaude
from installer.steps import Status
from test_plugins_step import go

OLD = ('legion@legion', 'legion-full@legion')
UPDATE = ['claude', 'plugin', 'update']


class OldPluginsUpdated(unittest.TestCase):
    def test_each_old_plugin_still_installed_is_updated_and_none_is_removed(self):
        for old in OLD:
            with self.subTest(old=old):
                f = FakeClaude(plugins=['solis@legion', old], marketplaces=['legion'])
                o, _ = go(f)
                self.assertEqual([m for m in f.mutations if m[:3] == UPDATE], [[*UPDATE, old]])
                self.assertFalse([m for m in f.mutations if m[:3] == ['claude', 'plugin', 'uninstall']])
                self.assertIn(old, f.plugins)
                self.assertNotEqual(o.status, Status.FAILED)

    def test_old_plugin_not_installed_is_not_touched(self):
        f = FakeClaude(plugins=['solis@legion'], marketplaces=['legion'])
        go(f)
        self.assertEqual([m for m in f.mutations if m[:3] == UPDATE], [])

    def test_failed_old_update_is_a_note_and_the_step_still_succeeds(self):
        f = FakeClaude(plugins=['solis@legion', 'legion@legion'], marketplaces=['legion'],
                       fail=[(*UPDATE, 'legion@legion')])
        o, _ = go(f)
        self.assertNotEqual(o.status, Status.FAILED)
        self.assertIn('The old legion plugin could not be updated, so questions may come twice. '
                      'Run: claude plugin update legion@legion', o.message)

    def test_no_old_update_when_solis_itself_failed_to_install(self):
        f = FakeClaude(plugins=['legion@legion'], marketplaces=['legion'], fail=[('claude', 'plugin', 'install', 'solis@legion')])
        o, _ = go(f)
        self.assertEqual(o.status, Status.FAILED)
        self.assertEqual([m for m in f.mutations if m[:3] == UPDATE], [])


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
