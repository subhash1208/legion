"""solis uninstall: which parts are built, what counts as Solis's, and what each part removes."""
import json, os, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import SKILL_MARK, Sandbox  # noqa: E402
from fake_claude import FakeClaude  # noqa: E402
from installer import floor  # noqa: E402
from installer.uninstall import LEFT_HINT  # noqa: E402

LEFT_MEMORY = 'Left alone: memory (you had it before Solis, or Solis cannot tell).'
LEFT_CONTEXT7 = 'Left alone: context7 (you had it before Solis, or Solis cannot tell).'
MEMORY_REMOVE = ['claude', 'mcp', 'remove', 'memory', '--scope', 'user']


class WalkParts(Sandbox):
    def solis_memory(self):
        """A memory helper whose command runs from the Solis folder."""
        return {'memory': f'node {self.solis}/mcp/node_modules/@modelcontextprotocol/server-memory/dist/index.js'}

    def write_projects(self, folder, key='k'):
        self.solis.mkdir(parents=True, exist_ok=True)
        (self.solis / 'projects.json').write_text(json.dumps({'version': 1, 'folders': {key: {'path': str(folder)}}}),
                                                   encoding='utf-8')

    def test_users_own_memory_tool_is_left(self):
        fake = FakeClaude(mcps=['memory'], commands={'memory': 'npx -y @someone/memory'})
        parts, left = self.build(fake)
        self.assertNotIn('mcp', [p.key for p in parts])
        self.assertIn(LEFT_MEMORY, left)

    def test_memory_tool_with_windows_separators_is_found(self):
        fake = FakeClaude(mcps=['memory'], commands={'memory': f'node {str(self.solis).replace("/", chr(92))}\\mcp\\index.js'})
        parts, _ = self.build(fake)
        self.assertIn('mcp', [p.key for p in parts])

    def test_memory_tool_in_a_look_alike_folder_is_left(self):
        # the Solis folder's name is a prefix of another folder's name: that tool is not Solis's
        fake = FakeClaude(mcps=['memory'], commands={'memory': f'node {self.solis}-old/memory.js'})
        parts, left = self.build(fake)
        self.assertNotIn('mcp', [p.key for p in parts])
        self.assertIn(LEFT_MEMORY, left)

    def test_old_install_without_record(self):
        self.make_solis()
        self.write_settings({'permissions': {'deny': [*floor.floor_rules(), 'Bash(npm test)']}})
        fake = FakeClaude(plugins=['solis@legion', 'context7@claude-plugins-official'],
                          marketplaces=['legion', 'claude-plugins-official'], mcps=['memory'], commands=self.solis_memory())
        parts, left = self.build(fake)
        self.assertEqual([p.key for p in parts], ['plugins', 'mcp', 'settings', 'home'])
        self.assertIn(LEFT_CONTEXT7, left)
        r = self.uninstall_run(fake, all_=True)
        self.assertEqual(self.settings(), {'permissions': {'deny': ['Bash(npm test)']}})
        self.assertNotIn(['claude', 'plugin', 'uninstall', 'context7@claude-plugins-official', '--scope', 'user'], fake.mutations)
        self.assertIn(MEMORY_REMOVE, fake.mutations)
        self.assertEqual(r.code, 0)

    def test_plugin_only_without_pin_record_or_app_keeps_rules(self):
        self.solis.mkdir()
        (self.solis / 'applied.json').write_text('{}', encoding='utf-8')
        (self.solis / 'projects.json').write_text('{}', encoding='utf-8')
        deny = [*floor.floor_rules(), 'Bash(npm test)']
        self.write_settings({'permissions': {'deny': deny}})
        fake = FakeClaude(plugins=['solis@legion'], marketplaces=['legion'])
        parts, _ = self.build(fake)
        self.assertNotIn('settings', [p.key for p in parts])
        self.uninstall_run(fake, all_=True)
        self.assertEqual(self.settings(), {'permissions': {'deny': deny}})  # no pin, no record, no app: not Solis's rules to remove

    def test_full_install_record_still_removes_safety_rules(self):
        self.make_solis()
        self.record(floor_rules=floor.floor_rules())
        self.write_settings({'permissions': {'deny': [*floor.floor_rules(), 'Bash(npm test)']}})
        self.uninstall_run(FakeClaude(), all_=True)
        self.assertEqual(self.settings(), {'permissions': {'deny': ['Bash(npm test)']}})

    def test_full_install_with_python_pin_still_removes_safety_rules(self):
        self.make_solis('app/VERSION', 'python')
        self.write_settings({'permissions': {'deny': [*floor.floor_rules(), 'Bash(npm test)']}})
        self.uninstall_run(FakeClaude(), all_=True)
        self.assertEqual(self.settings(), {'permissions': {'deny': ['Bash(npm test)']}})

    def test_marketplace_used_by_another_plugin_stays(self):
        self.record(plugins=['solis@legion'], marketplaces=['legion', 'claude-plugins-official'])
        fake = FakeClaude(plugins=['solis@legion', 'superpowers@claude-plugins-official'],
                          marketplaces=['legion', 'claude-plugins-official'])
        parts, _ = self.build(fake)
        parts[0].remove()
        self.assertIn(['claude', 'plugin', 'marketplace', 'remove', 'legion'], fake.mutations)
        self.assertNotIn(['claude', 'plugin', 'marketplace', 'remove', 'claude-plugins-official'], fake.mutations)

    def test_failed_plugin_keeps_its_marketplace(self):
        self.record(plugins=['solis@legion'], marketplaces=['legion'])
        fake = FakeClaude(plugins=['solis@legion'], marketplaces=['legion'],
                          fail=[('claude', 'plugin', 'uninstall', 'solis@legion')])
        parts, _ = self.build(fake)
        lines = parts[0].remove()
        self.assertIn('Could not: remove plugin solis@legion. Run: claude plugin uninstall solis@legion --scope user', lines)
        self.assertIn('Left: marketplace legion (a plugin from it could not be removed).', lines)
        self.assertNotIn(['claude', 'plugin', 'marketplace', 'remove', 'legion'], fake.mutations)

    def test_plugin_already_moved_away_counts_as_removed_and_marketplace_goes(self):
        self.record(plugins=['legion@legion'], marketplaces=['legion'])
        gone = 'Plugin "legion@legion" not found in installed plugins'
        fake = FakeClaude(plugins=['legion@legion'], marketplaces=['legion'],
                          errors=[(('claude', 'plugin', 'uninstall', 'legion@legion'), gone)])
        parts, _ = self.build(fake)
        lines = parts[0].remove()
        self.assertIn('Removed: plugin legion@legion.', lines)
        self.assertFalse([line for line in lines if line.startswith('Could not')])
        self.assertIn(['claude', 'plugin', 'marketplace', 'remove', 'legion'], fake.mutations)

    def test_solis_plugin_is_removed_before_its_helpers(self):
        self.record(plugins=['ponytail@legion', 'solis@legion'])
        fake = FakeClaude(plugins=['ponytail@legion', 'solis@legion'])
        parts, _ = self.build(fake)
        parts[0].remove()
        self.assertEqual([m[3] for m in fake.mutations], ['solis@legion', 'ponytail@legion'])

    def test_project_skills_removed_and_run_files_kept(self):
        proj = self.tmp / 'proj'
        self.write_skill(proj, 'solis-run')
        self.write_skill(proj, 'solis-mine', marked=False)
        (proj / '.solis').mkdir()
        self.write_projects(proj)
        parts, _ = self.build(FakeClaude())
        self.assertEqual([p.key for p in parts], ['projects'])
        parts[0].remove()
        self.assertFalse((proj / '.claude' / 'skills' / 'solis-run').exists())
        self.assertTrue((proj / '.claude' / 'skills' / 'solis-mine').is_dir())
        self.assertTrue((proj / '.solis').is_dir())

    def test_solis_symlink_to_a_folder_outside_is_not_removed(self):
        proj, outside = self.tmp / 'proj', self.tmp / 'outside'
        outside.mkdir()
        (outside / 'SKILL.md').write_text(SKILL_MARK + '\n', encoding='utf-8')
        (proj / '.claude' / 'skills').mkdir(parents=True)
        try: os.symlink(outside, proj / '.claude' / 'skills' / 'solis-link', target_is_directory=True)
        except (OSError, NotImplementedError): self.skipTest('symlinks cannot be made here')
        self.write_projects(proj)
        parts, _ = self.build(FakeClaude())
        self.assertNotIn('projects', [p.key for p in parts])
        self.assertTrue((outside / 'SKILL.md').exists())

    def test_non_solis_home_without_command_file_is_left_alone(self):
        self.solis.mkdir()
        (self.solis / 'notes.txt').write_text('mine\n', encoding='utf-8')
        _, left = self.build(FakeClaude())
        self.assertIn(f"Left alone: {self.solis} (Solis cannot tell that everything in it is Solis's).", left)

    def test_solis_home_is_not_reported_as_left_alone(self):
        self.make_solis()
        _, left = self.build(FakeClaude())
        self.assertFalse([line for line in left if "Solis cannot tell that everything" in line])

    def test_project_security_is_put_back(self):
        proj = self.tmp / 'proj'
        (proj / '.claude').mkdir(parents=True)
        (proj / '.claude' / 'settings.local.json').write_text('{"permissions": {"defaultMode": "acceptEdits"}}', encoding='utf-8')
        self.write_projects(proj)
        self.record(project_security={'k': {'permissions.defaultMode': {'before': 'default'}}})
        parts, _ = self.build(FakeClaude())
        parts[0].remove()
        self.assertEqual(json.loads((proj / '.claude' / 'settings.local.json').read_text(encoding='utf-8')),
                         {'permissions': {'defaultMode': 'default'}})

    def test_settings_restores_security_and_main_model(self):
        self.write_settings({'permissions': {'defaultMode': 'acceptEdits'}, 'model': 'opus',
                             'modelSettings': {'opus': {'effortLevel': 'high'}}, 'theme': 'dark'})
        self.record(security={'permissions.defaultMode': {'before': 'default'}})
        (self.solis / 'applied.json').write_text('{"main_model": "opus", "main_effort": "high"}', encoding='utf-8')
        parts, _ = self.build(FakeClaude())
        lines = parts[0].remove()
        self.assertEqual(self.settings(), {'permissions': {'defaultMode': 'default'}, 'theme': 'dark'})
        self.assertIn("Removed: Solis's changes to your Claude settings (security settings, main model).", lines)

    def test_backups_alone_make_the_settings_part(self):
        self.write_settings({'theme': 'dark'})
        (self.claude / 'settings.json.solis-backup').write_text('{}', encoding='utf-8')
        proj = self.tmp / 'proj'
        (proj / '.claude').mkdir(parents=True)
        (proj / '.claude' / 'settings.local.json.solis-backup').write_text('{}', encoding='utf-8')
        self.write_projects(proj)
        parts, _ = self.build(FakeClaude())
        self.assertIn('settings', [p.key for p in parts])
        parts[[p.key for p in parts].index('settings')].remove()
        self.assertFalse((self.claude / 'settings.json.solis-backup').exists())
        self.assertFalse((proj / '.claude' / 'settings.local.json.solis-backup').exists())
        self.assertEqual(self.settings(), {'theme': 'dark'})

    def test_record_from_another_version_is_treated_as_no_record(self):
        self.make_solis()
        (self.solis / 'installed.json').write_text('{"version": 2, "plugins": ["ponytail@other"]}', encoding='utf-8')
        with self.assertLogs('installer.receipt', 'WARNING'):
            parts, _ = self.build(FakeClaude(plugins=['ponytail@other', 'solis@legion']))
        self.assertEqual([p.key for p in parts], ['plugins', 'home'])

    def test_damaged_record_is_treated_as_no_record(self):
        self.make_solis()
        (self.solis / 'installed.json').write_text('not json', encoding='utf-8')
        with self.assertLogs('installer.receipt', 'WARNING'):
            parts, _ = self.build(FakeClaude(plugins=['solis@legion']))
        self.assertEqual([p.key for p in parts], ['plugins', 'home'])


class LeftHintPrinted(Sandbox):
    def test_left_hint_printed_once_after_the_left_alone_lines(self):
        self.make_solis()
        fake = FakeClaude(plugins=['solis@legion', 'context7@claude-plugins-official'],
                          marketplaces=['legion', 'claude-plugins-official'])
        r = self.uninstall_run(fake, dry_run=True)
        lines = r.out.splitlines()
        self.assertIn('  1. ', r.out)
        self.assertEqual(lines.count(LEFT_HINT), 1)
        self.assertLess(lines.index(LEFT_CONTEXT7), lines.index(LEFT_HINT))

    def test_left_hint_absent_when_nothing_is_left_alone(self):
        self.make_solis()
        fake = FakeClaude(plugins=['solis@legion'], marketplaces=['legion'])
        r = self.uninstall_run(fake, dry_run=True)
        self.assertIn('  1. ', r.out)
        self.assertNotIn(LEFT_HINT, r.out)


if __name__ == '__main__':
    unittest.main()
