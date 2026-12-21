"""Plugins step: Legion's marketplace pinned to main, same-source checks, saved settings repin, in temp folders."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from fake_claude import FakeClaude  # noqa: E402
from installer import floor, plugins  # noqa: E402
from installer.steps import Context, Options, Status  # noqa: E402
from installer.ui import Ui  # noqa: E402

PINNED = 'subhash1208/legion#main'
UNPINNED = {'source': 'github', 'repo': 'subhash1208/legion'}
NOTE = "Pointed Legion's saved marketplace entry in settings.json at subhash1208/legion#main."
FOLLOWS_DEFAULT = ("Your Legion install follows GitHub's default branch, not main. "
                   'To move it to main: legion uninstall, then run the installer again.')


class SameSourceTest(unittest.TestCase):
    def test_same_source_ignores_the_ref(self):
        self.assertTrue(plugins.same_source('subhash1208/legion#main', 'subhash1208/legion'))
        self.assertTrue(plugins.same_source('https://github.com/Subhash1208/Legion.git#main', 'subhash1208/legion'))
        self.assertTrue(plugins.same_source('o/r#dev', 'o/r#main'))

    def test_same_source_other_repo_is_different_even_with_ref(self):
        self.assertFalse(plugins.same_source('me/legion#main', 'subhash1208/legion'))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='legion-repin-test-')
        self.addCleanup(tmp.cleanup)
        self.home, self.legion = Path(tmp.name) / 'claude', Path(tmp.name) / 'legion'
        self.home.mkdir()
        self.settings, self.backup = self.home / 'settings.json', self.home / 'settings.json.legion-backup'

    def write_settings(self, data):
        self.settings.write_text(data if isinstance(data, str) else json.dumps(data), encoding='utf-8')

    def read_settings(self):
        return json.loads(self.settings.read_text(encoding='utf-8'))

    def ui(self):
        return Ui(False, False, out=lambda _: None, read=lambda q: self.fail('prompted: ' + q))

    def ctx(self, fake=None, dry_run=False):
        env = {'CLAUDE_CONFIG_DIR': str(self.home), 'LEGION_HOME': str(self.legion)}
        return Context(self.ui(), fake, env, Options(dry_run=dry_run))

    def step(self, fake):
        return plugins.step_plugins(self.ctx(fake))


class RepinTest(Base):
    def test_repin_unpinned_same_repo_entry_keeps_auto_update_and_backs_up(self):
        original = {'model': 'opus', 'extraKnownMarketplaces': {'legion': {'source': UNPINNED, 'autoUpdate': True}}}
        self.write_settings(original)
        self.assertEqual(plugins.repin_saved_source(self.ctx(), PINNED), NOTE)
        entry = self.read_settings()['extraKnownMarketplaces']['legion']
        self.assertEqual(entry, {'source': {'source': 'github', 'repo': 'subhash1208/legion', 'ref': 'main'}, 'autoUpdate': True})
        self.assertEqual(self.read_settings()['model'], 'opus')
        self.assertEqual(json.loads(self.backup.read_text(encoding='utf-8')), original)

    def test_repin_keeps_the_first_backup(self):
        first = {'first': 1, 'extraKnownMarketplaces': {'legion': {'source': UNPINNED}}}
        self.write_settings(first)
        plugins.repin_saved_source(self.ctx(), PINNED)
        self.write_settings({'second': 2, 'extraKnownMarketplaces': {'legion': {'source': UNPINNED}}})
        self.assertEqual(plugins.repin_saved_source(self.ctx(), PINNED), NOTE)
        self.assertEqual(json.loads(self.backup.read_text(encoding='utf-8')), first)

    def test_repin_dry_run_writes_nothing_and_says_would(self):
        text = json.dumps({'extraKnownMarketplaces': {'legion': {'source': UNPINNED}}})
        self.write_settings(text)
        self.assertEqual(plugins.repin_saved_source(self.ctx(dry_run=True), PINNED),
                         "Would point Legion's saved marketplace entry in settings.json at subhash1208/legion#main.")
        self.assertEqual(self.settings.read_text(encoding='utf-8'), text)
        self.assertFalse(self.backup.exists())

    def test_repin_keeps_other_source_keys(self):
        self.write_settings({'extraKnownMarketplaces': {'legion': {'source': dict(UNPINNED, sparsePaths=['installer'])}}})
        self.assertEqual(plugins.repin_saved_source(self.ctx(), PINNED), NOTE)
        self.assertEqual(self.read_settings()['extraKnownMarketplaces']['legion']['source'],
                         {'source': 'github', 'repo': 'subhash1208/legion', 'ref': 'main', 'sparsePaths': ['installer']})

    def test_repin_other_repo_entry_is_untouched(self):
        text = {'extraKnownMarketplaces': {'legion': {'source': {'source': 'github', 'repo': 'me/fork'}}}}
        self.write_settings(text)
        self.assertEqual(plugins.repin_saved_source(self.ctx(), PINNED), '')
        self.assertEqual(self.read_settings(), text)
        self.assertFalse(self.backup.exists())

    def test_repin_already_pinned_to_same_ref_is_noop(self):
        text = {'extraKnownMarketplaces': {'legion': {'source': {'source': 'github', 'repo': 'subhash1208/legion', 'ref': 'main'}}}}
        self.write_settings(text)
        self.assertEqual(plugins.repin_saved_source(self.ctx(), PINNED), '')
        self.assertEqual(self.read_settings(), text)
        self.assertFalse(self.backup.exists())

    def test_repin_without_saved_entry_or_ref_is_noop(self):
        self.assertEqual(plugins.repin_saved_source(self.ctx(), PINNED), '')
        self.assertFalse(self.settings.exists())
        self.write_settings({'extraKnownMarketplaces': {'legion': {'source': UNPINNED}}})
        self.assertEqual(plugins.repin_saved_source(self.ctx(), 'subhash1208/legion'), '')
        self.assertEqual(self.read_settings()['extraKnownMarketplaces']['legion']['source'], UNPINNED)

    def test_repin_unreadable_settings_returns_none_and_keeps_file(self):
        for text in ('{bad', '[1, 2]'):
            self.write_settings(text)
            self.assertIsNone(plugins.repin_saved_source(self.ctx(), PINNED), text)
            self.assertEqual(self.settings.read_text(encoding='utf-8'), text)
        self.settings.write_bytes(b'\xff{')
        self.assertIsNone(plugins.repin_saved_source(self.ctx(), PINNED))

    def test_repin_write_failure_returns_none(self):
        self.write_settings({'extraKnownMarketplaces': {'legion': {'source': UNPINNED}}})
        with mock.patch.object(floor, 'write_json_atomic', side_effect=OSError('disk full')):
            self.assertIsNone(plugins.repin_saved_source(self.ctx(), PINNED))


class StepRepinTest(Base):
    def test_fresh_add_repins_saved_entry_before_adding_marketplace(self):
        self.write_settings({'extraKnownMarketplaces': {'legion': {'source': UNPINNED, 'autoUpdate': True}}})
        f = FakeClaude()
        o = self.step(f)
        self.assertEqual(o.status, Status.DONE)
        self.assertIn(['claude', 'plugin', 'marketplace', 'add', PINNED, '--scope', 'user'], f.mutations)
        self.assertEqual(f.refs['legion'], 'main')
        self.assertIn(NOTE, o.message)

    def test_existing_unpinned_marketplace_gets_one_note_and_step_is_ok(self):
        f = FakeClaude(marketplaces=['legion'])
        o = self.step(f)
        self.assertEqual(o.status, Status.DONE)
        self.assertIn(FOLLOWS_DEFAULT, o.message)
        self.assertNotIn('points to', o.message)
        self.assertNotIn('marketplace remove', o.message)
        self.assertFalse([m for m in f.mutations if m[:4] == ['claude', 'plugin', 'marketplace', 'add'] and 'subhash1208/legion' in m[4]])

    def test_add_failing_after_repin_failure_suggests_uninstall(self):
        self.write_settings('{bad')
        f = FakeClaude(fail=[('claude', 'plugin', 'marketplace', 'add', PINNED)])
        o = self.step(f)
        self.assertEqual(o.status, Status.FAILED)
        self.assertIn('could not add marketplace legion', o.message)
        self.assertIn('legion uninstall', o.message)

    def test_legion_already_registered_never_repins(self):
        original = {'extraKnownMarketplaces': {'legion': {'source': UNPINNED}}}
        self.write_settings(original)
        with mock.patch.object(plugins, 'repin_saved_source') as repin:
            self.step(FakeClaude(marketplaces=['legion']))
        repin.assert_not_called()
        self.assertEqual(self.read_settings(), original)
        self.assertFalse(self.backup.exists())


if __name__ == '__main__':
    unittest.main()
