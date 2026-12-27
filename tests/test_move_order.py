"""I1: the old ~/.legion moves to ~/.solis only after the plugins step worked. Temp folders only; fakes for claude."""
import json, unittest

from installer import paths
from old_install_support import snapshot
from test_installer_e2e import Fake
from test_old_install_e2e import OldInstall

STILL_OLD = 'Your old Legion install is still in place and still works. Run the installer again when this is fixed.'
FAIL_SOLIS = {('claude', 'plugin', 'install', 'solis@legion')}


class FailedPlugins(OldInstall):
    def test_failed_solis_install_on_old_home_stops_before_the_move(self):
        self.build_old()
        fake, claude, bin_dir = self.fake(), snapshot(self.claude), snapshot(self.bin)
        fake.fail = FAIL_SOLIS
        code, out = self.install(fake)
        self.assertEqual(code, 1)
        self.assertIn(STILL_OLD, out)
        self.assertIn('Step 2 of 6', out)
        self.assertNotIn('Step 3 of 6', out)  # no later step ran
        self.assertFalse(self.solis.exists())
        self.assertEqual(snapshot(self.claude), claude)
        self.assertEqual(snapshot(self.bin), bin_dir)
        self.assertEqual([m for m in fake.mutations if m[:3] == ['claude', 'mcp', 'add']], [])

    def test_later_good_run_finishes_the_move(self):
        self.build_old()
        fake = self.fake()
        fake.fail = FAIL_SOLIS
        self.install(fake)
        code, out = self.install(self.fake())
        self.assertEqual(code, 0)
        self.assertNotIn(STILL_OLD, out)
        self.assertIn('Copied your settings from ~/.legion to ~/.solis', out)
        self.assertTrue(paths.is_own(self.solis))
        self.assertEqual((self.solis / 'approvals-asks.json').read_bytes(), (self.legion / 'approvals-asks.json').read_bytes())

    def test_failed_plugins_step_without_an_old_install_goes_on(self):
        fake = Fake()
        fake.fail = FAIL_SOLIS
        code, out = self.install(fake)
        self.assertEqual(code, 1)
        self.assertNotIn(STILL_OLD, out)
        self.assertIn('Step 6 of 6', out)
        self.assertTrue(fake.mcps)

    def test_failed_prereqs_moves_nothing(self):
        self.build_old()
        fake = self.fake()
        fake.fail = {('claude', '--version')}
        code, out = self.install(fake)
        self.assertEqual(code, 1)
        self.assertNotIn('Step 2 of 6', out)
        self.assertFalse(self.solis.exists())

    def test_dry_run_changes_nothing(self):
        self.build_old()
        before = snapshot(self.home)
        fake = self.fake()
        fake.dry_run = True
        code, out = self.install(fake, '--dry-run')
        self.assertEqual(code, 0)
        self.assertIn('Would copy your settings from ~/.legion to ~/.solis.', out)
        self.assertEqual(snapshot(self.home), before)

    def test_custom_solis_home_is_never_moved(self):
        self.build_old()
        custom = self.home / 'custom'
        self.env['SOLIS_HOME'] = str(custom)
        before = snapshot(self.legion)
        code, out = self.install(self.fake())
        self.assertEqual(code, 0)
        self.assertNotIn('Copied your settings', out)
        self.assertFalse(self.solis.exists())
        self.assertTrue(paths.is_own(custom))
        self.assertEqual(snapshot(self.legion), before)

    def test_profile_answers_end_up_in_solis(self):
        self.build_old()
        code, _ = self.install(self.fake(), '--security', 'manual', '--profile', 'address=Ava')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads((self.solis / 'profile.json').read_text(encoding='utf-8'))['address'], 'Ava')


if __name__ == '__main__':
    unittest.main()
