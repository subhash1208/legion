"""B8, B9 and B15: old agents removed, one settings backup kept, and the old claude.ai copy said once. Temp folders only."""
import json, tempfile, unittest
from pathlib import Path

from installer import companions, floor, routing_apply as ra

ROOT = Path(__file__).resolve().parents[1]
AGENT = '---\nname: {n}\ndescription: "the {n}"\nmodel: claude-haiku-5-5\neffort: medium\ntools: Read\n---\n\nBody of {n}.\n'
OLD_AGENT = '---\nname: legion-routed\n---\n<!-- legion-routed 0.8.1 -->\nold body\n'


class TempCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)


class OldAgents(TempCase):
    def setUp(self):
        super().setUp()
        self.plugin, self.claude, self.solis = self.tmp / 'plugin', self.tmp / 'claude', self.tmp / 'solis'
        (self.plugin / 'agent-templates').mkdir(parents=True)
        (self.plugin / '.claude-plugin').mkdir()
        (self.plugin / '.claude-plugin' / 'plugin.json').write_text('{"name": "solis", "version": "0.9.0"}', encoding='utf-8')
        for n in ('implementer', 'reviewer'):
            (self.plugin / 'agent-templates' / f'{n}.md').write_text(AGENT.format(n=n), encoding='utf-8')
        (self.claude / 'agents').mkdir(parents=True)

    def test_legion_routed_agents_are_removed_and_the_users_own_legion_file_stays(self):
        agents = self.claude / 'agents'
        (agents / 'legion-implementer.md').write_text(OLD_AGENT, encoding='utf-8')
        (agents / 'legion-reviewer.md').write_text(OLD_AGENT, encoding='utf-8')
        (agents / 'legion-mine.md').write_text('# my own, no mark\n', encoding='utf-8')
        ra.apply(self.plugin, self.claude, self.solis, 'max')
        names = sorted(p.name for p in agents.iterdir())
        self.assertEqual(names, ['legion-mine.md', 'solis-implementer.md', 'solis-reviewer.md'])

    def test_solis_agents_lists_both_kinds_and_not_the_users_own_file(self):
        agents = self.claude / 'agents'
        (agents / 'solis-x.md').write_text(f'<!-- {ra.MARKER} -->\n', encoding='utf-8')
        (agents / 'legion-old.md').write_text(OLD_AGENT, encoding='utf-8')
        (agents / 'legion-mine.md').write_text('# mine\n', encoding='utf-8')
        self.assertEqual([p.name for p in ra.solis_agents(agents)], ['legion-old.md', 'solis-x.md'])


class SettingsBackup(TempCase):
    def setUp(self):
        super().setUp()
        self.home, self.settings = self.tmp / 'solis', self.tmp / 'settings.json'
        self.home.mkdir()

    def test_first_edit_keeps_one_copy_of_the_original(self):
        self.settings.write_text('{"a": 1}', encoding='utf-8')
        floor.backup_once(self.home, self.settings)
        self.assertEqual(Path(str(self.settings) + '.solis-backup').read_text(encoding='utf-8'), '{"a": 1}')

    def test_existing_backup_of_either_name_is_not_replaced(self):
        for suffix in ('.solis-backup', '.legion-backup'):
            with self.subTest(suffix=suffix):
                self.settings.write_text('{"now": 2}', encoding='utf-8')
                backup = self.tmp / ('settings.json' + suffix)
                backup.write_text('{"first": 1}', encoding='utf-8')
                floor.backup_once(self.home, self.settings)
                self.assertEqual(backup.read_text(encoding='utf-8'), '{"first": 1}')
                self.assertEqual((self.tmp / 'settings.json.solis-backup').exists(), suffix == '.solis-backup')
                backup.unlink()

    def test_missing_settings_file_makes_no_backup(self):
        floor.backup_once(self.home, self.settings)
        self.assertFalse((self.tmp / 'settings.json.solis-backup').exists())


class OldCopy(TempCase):
    def setUp(self):
        super().setUp()
        self.claude = self.tmp / 'claude'
        self.plugins = self.claude / 'plugins'
        (self.plugins / 'synced' / 'abc' / 'legion' / '.claude-plugin').mkdir(parents=True)
        self.solis = self.tmp / 'solis'
        self.solis.mkdir()

    def write(self, installed, version):
        self.plugins.mkdir(parents=True, exist_ok=True)
        (self.plugins / 'installed_plugins.json').write_text(json.dumps({'plugins': installed}), encoding='utf-8')
        (self.plugins / 'synced' / 'abc' / 'legion' / '.claude-plugin' / 'plugin.json').write_text(
            json.dumps({'name': 'legion', 'version': version}), encoding='utf-8')

    def test_old_synced_copy_with_no_local_legion_is_detected(self):
        self.write({'solis@legion': [{}]}, '0.8.1')
        self.assertTrue(companions.old_copy(self.claude))

    def test_synced_copy_at_or_above_0_9_0_is_not_detected(self):
        for version in ('0.9.0', '0.9.1', '1.0.0'):
            with self.subTest(version=version):
                self.write({'solis@legion': [{}]}, version)
                self.assertFalse(companions.old_copy(self.claude))

    def test_local_legion_plugin_present_means_not_old_copy(self):
        self.write({'solis@legion': [{}], 'legion@legion': [{}]}, '0.8.1')
        self.assertFalse(companions.old_copy(self.claude))

    def test_unreadable_lists_count_as_no(self):
        self.assertFalse(companions.old_copy(self.claude))
        (self.plugins / 'installed_plugins.json').write_text('not json', encoding='utf-8')
        self.assertFalse(companions.old_copy(self.claude))

    def test_check_says_the_old_copy_line_once(self):
        self.write({'solis@legion': [{}]}, '0.8.1')
        first = companions.check(ROOT, self.claude, self.solis)
        self.assertIn(companions.OLD_COPY, first)
        self.assertNotIn(companions.OLD_COPY, companions.check(ROOT, self.claude, self.solis))
        record = json.loads((self.solis / 'companions.json').read_text(encoding='utf-8'))
        self.assertIs(record.get('old_copy'), True)


if __name__ == '__main__':
    unittest.main()
