"""solis uninstall: the questions, dry run, the final confirm, the tools choice, and the order of removal."""
import os, sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import Sandbox  # noqa: E402
from fake_claude import FakeClaude  # noqa: E402
from installer import floor, uninstall_tools  # noqa: E402

REFUSE = ("Run solis uninstall in your own terminal, not inside Claude: it removes Solis's safety rules. "
          'Away from your computer? A remote desktop app lets you reach its terminal.')
ASK_TOOLS = 'Keep them, or remove them too? [keep/remove] '
CONFIRM = 'Type yes to remove these: '
NOTHING_FOUND = 'Solis is not installed here: nothing to remove.'
NOTHING_CHANGED = 'Nothing was changed.'
EXE = 'claude.exe' if os.name == 'nt' else 'claude'


class UninstallFlow(Sandbox):
    def full_install(self):
        """Everything Solis installs, with the record that the installer writes."""
        self.make_solis()
        self.record(plugins=['solis@legion', 'ponytail@legion'], marketplaces=['legion'],
                    mcp=['memory', 'sequential-thinking'], floor_rules=floor.floor_rules(), fork_env=True)
        self.write_settings({'permissions': {'deny': [*floor.floor_rules(), 'Bash(npm test)']},
                             'env': {'CLAUDE_CODE_FORK_SUBAGENT': '0'},
                             'extraKnownMarketplaces': {'legion': {'source': {'source': 'github', 'repo': 'subhash1208/legion'}}}})
        self.add_agent('solis-architect.md', '<!-- solis-routed version=0.3.0 -->\n')
        self.add_agent('solis-mine.md', '# my own agent\n')
        self.add_script()
        proj = self.tmp / 'proj'
        self.write_skill(proj, 'solis-run')
        (proj / '.solis').mkdir()
        (proj / '.solis' / 'run.json').write_text('{}\n', encoding='utf-8')
        (self.solis / 'projects.json').write_text(f'{{"version": 1, "folders": {{"k": {{"path": "{proj.as_posix()}"}}}}}}',
                                                   encoding='utf-8')
        return FakeClaude(plugins=['solis@legion', 'ponytail@legion', 'context7@claude-plugins-official'],
                          marketplaces=['legion', 'claude-plugins-official'], mcps=['memory', 'sequential-thinking'],
                          commands={'memory': f'node {self.solis}/mcp/memory.js'}), proj

    def test_refuses_inside_claude(self):
        fake, _ = self.full_install()
        r = self.uninstall_run(fake, all_=True, env={**self.env, 'CLAUDECODE': '1'})
        self.assertEqual((r.code, r.out), (1, REFUSE + '\n'))
        self.assertEqual((fake.calls, r.prompts), ([], []))

    def test_nothing_installed(self):
        r = self.uninstall_run(FakeClaude())
        self.assertEqual((r.code, r.out), (0, NOTHING_FOUND + '\n'))
        self.assertEqual(r.prompts, [])

    def test_dry_run_changes_nothing(self):
        fake, proj = self.full_install()
        r = self.uninstall_run(fake, dry_run=True)
        self.assertEqual(r.code, 0)
        self.assertTrue(r.out.startswith('Solis will remove what it installed. Your project run files stay.\n\n  1. '))
        self.assertIn('  6. ', r.out)
        self.assertIn('Close every Claude Code window first', r.out)
        self.assertTrue(r.out.endswith('Dry run: nothing was changed.\n'))
        self.assertEqual((r.prompts, fake.mutations, r.calls), ([], [], []))
        self.assertTrue((self.solis / 'app' / 'VERSION').exists() and (self.bin / 'solis').exists())
        self.assertTrue((proj / '.claude' / 'skills' / 'solis-run').exists())

    def test_not_yes_changes_nothing(self):
        fake, _ = self.full_install()
        r = self.uninstall_run(fake, answers=['y'] * 7, confirmed=False)
        self.assertEqual((r.code, r.prompts[-1]), (1, CONFIRM))
        self.assertTrue(r.out.endswith(NOTHING_CHANGED + '\n'))
        self.assertEqual(fake.mutations, [])
        self.assertTrue((self.solis / 'app' / 'VERSION').exists())

    def test_no_answers_skips_the_final_question(self):
        fake, _ = self.full_install()
        r = self.uninstall_run(fake)
        self.assertEqual((r.code, r.out.splitlines()[-1]), (0, NOTHING_CHANGED))
        self.assertNotIn(CONFIRM, r.prompts)
        self.assertEqual(fake.mutations, [])

    def test_all_removes_solis_parts_in_order(self):
        fake, proj = self.full_install()
        r = self.uninstall_run(fake, all_=True)
        self.assertEqual((r.code, r.prompts), (0, [CONFIRM]))
        self.assertEqual(fake.mutations, [
            ['claude', 'plugin', 'uninstall', 'solis@legion', '--scope', 'user'],
            ['claude', 'plugin', 'uninstall', 'ponytail@legion', '--scope', 'user'],
            ['claude', 'plugin', 'marketplace', 'remove', 'legion'],
            ['claude', 'mcp', 'remove', 'memory', '--scope', 'user'],
            ['claude', 'mcp', 'remove', 'sequential-thinking', '--scope', 'user']])
        self.assertEqual(self.settings(), {'permissions': {'deny': ['Bash(npm test)']}})
        self.assertFalse((self.claude / 'agents' / 'solis-architect.md').exists())
        self.assertTrue((self.claude / 'agents' / 'solis-mine.md').exists())
        self.assertFalse((self.bin / 'solis').exists())
        self.assertFalse((proj / '.claude' / 'skills' / 'solis-run').exists())
        self.assertTrue((proj / '.solis' / 'run.json').exists())
        self.assertFalse(self.solis.exists())
        marks = ['Removed: plugin solis@legion.', 'Removed: plugin ponytail@legion.', 'Removed: marketplace legion.',
                 'Removed: helper tool memory.', "Removed: Solis's changes to your Claude settings",
                 'Removed: 1 Solis agent file(s).', f'Removed: {self.bin / "solis"}.', "Removed: Solis's folder"]
        found = [r.out.index(m) for m in marks]
        self.assertEqual(found, sorted(found))

    def test_second_run_finds_nothing(self):
        fake, _ = self.full_install()
        self.uninstall_run(fake, all_=True)
        r = self.uninstall_run(fake, all_=True)
        self.assertEqual((r.code, r.out), (0, NOTHING_FOUND + '\n'))

    def test_default_mode_asks_each_part(self):
        self.make_solis()
        self.record(plugins=['solis@legion'], floor_rules=floor.floor_rules())
        self.write_settings({'permissions': {'deny': floor.floor_rules()}})
        self.add_agent('solis-architect.md', '<!-- solis-routed version=0.3.0 -->\n')
        fake = FakeClaude(plugins=['solis@legion'])
        r = self.uninstall_run(fake, answers=['y', 'y', 'n', 'n'])
        parts = [p for p in r.prompts if p != CONFIRM]
        self.assertEqual(len(parts), 4)  # plugins, settings, agents, and the Solis folder
        self.assertTrue(all(p.startswith('Remove ') and p.endswith('? [y/N] ') for p in parts))
        self.assertEqual(fake.mutations[0][1:3], ['plugin', 'uninstall'])
        self.assertEqual(self.settings(), {})
        self.assertTrue((self.claude / 'agents' / 'solis-architect.md').exists())
        self.assertTrue((self.solis / 'app' / 'VERSION').exists())

    def test_tools_show_prints_commands(self):
        self.record(tools={'claude': 'npm', 'git': 'brew'})  # the record also marks the Solis folder: its part is asked first
        r = self.uninstall_run(FakeClaude(), answers=['n', 'keep'])
        self.assertIn('Tools the setup installed: Claude Code, Git.', r.out)
        self.assertIn('They stay. To remove one later:', r.out)
        self.assertIn('    npm uninstall -g @anthropic-ai/claude-code', r.out)
        self.assertIn('    brew uninstall git', r.out)
        self.assertEqual((r.prompts[-1], r.calls, r.code), (ASK_TOOLS, [], 0))
        self.assertTrue(r.out.endswith(NOTHING_CHANGED + '\n'))

    def test_tools_odd_or_empty_answer_keeps_them(self):
        for answer in ('', 'show', 'yes', 'delete'):
            with self.subTest(answer=answer):
                self.record(tools={'git': 'brew'})
                r = self.uninstall_run(FakeClaude(), answers=['n', answer])
                self.assertEqual((r.calls, r.code), ([], 0))
                self.assertIn('They stay. To remove one later:', r.out)

    def test_removal_list_names_the_chosen_parts_before_the_question(self):
        self.make_solis()
        self.record(plugins=['solis@legion'], floor_rules=floor.floor_rules())
        self.write_settings({'permissions': {'deny': floor.floor_rules()}})
        r = self.uninstall_run(FakeClaude(plugins=['solis@legion']), answers=['y', 'n', 'n', 'n'])
        block = '\nThese will be removed:\n  - The Solis plugin and its helpers (1 plugin)\nEverything else stays.\n'
        self.assertIn(block, r.out)
        self.assertEqual(r.prompts[-1], CONFIRM)

    def test_removal_list_includes_the_tools_when_chosen(self):
        self.record(tools={'claude': 'npm'})
        r = self.uninstall_run(FakeClaude(), answers=['n', 'remove'])
        self.assertIn('\nThese will be removed:\n  - The tools the setup installed (Claude Code)\nEverything else stays.\n', r.out)
        self.assertNotIn('They stay.', r.out)

    def test_removal_list_absent_when_nothing_is_chosen(self):
        self.record(tools={'git': 'brew'})
        r = self.uninstall_run(FakeClaude(), answers=['n', 'keep'])
        self.assertNotIn('These will be removed:', r.out)
        self.assertNotIn(CONFIRM, r.prompts)

    def test_tools_remove_calls_commands(self):
        self.record(tools={'claude': 'npm', 'git': 'brew'})
        r = self.uninstall_run(FakeClaude(), answers=['n', 'remove'])
        self.assertEqual(r.calls, [['npm', 'uninstall', '-g', '@anthropic-ai/claude-code'], ['brew', 'uninstall', 'git']])
        self.assertEqual((r.code, r.prompts[-1]), (0, CONFIRM))
        self.assertIn('Removed: Git.', r.out)

    def test_homebrew_script_is_left_alone_when_it_is_the_only_tool(self):
        self.record(tools={'homebrew': 'script'})  # the record also marks the Solis folder: its part is asked first
        r = self.uninstall_run(FakeClaude(), answers=['n'])
        self.assertEqual((r.code, r.calls), (0, []))
        self.assertNotIn(ASK_TOOLS, r.prompts)
        self.assertEqual(r.out.count('Left: Homebrew. '), 1)
        self.assertIn('Other programs may use it, so Solis leaves it. To remove it yourself, see '
                      'https://github.com/Homebrew/install#uninstall-homebrew', r.out)
        self.assertNotIn('brew uninstall', r.out)

    def test_homebrew_stays_out_of_the_tools_question_and_removal_list(self):
        self.record(tools={'git': 'brew', 'homebrew': 'script'})
        r = self.uninstall_run(FakeClaude(), answers=['n', 'remove'])
        self.assertEqual((r.code, r.calls), (0, [['brew', 'uninstall', 'git']]))
        self.assertEqual(r.prompts[1:], [ASK_TOOLS, CONFIRM])  # prompts[0] is the Solis folder's own question
        self.assertEqual(r.out.count('Left: Homebrew. '), 1)
        self.assertIn('Tools the setup installed: Git.', r.out)
        self.assertIn('  - The tools the setup installed (Git)', r.out)
        self.assertNotIn('Homebrew)', r.out)

    def test_tools_refused_at_final_question_runs_nothing(self):
        self.record(tools={'git': 'brew'})
        r = self.uninstall_run(FakeClaude(), answers=['n', 'remove'], confirmed=False)
        self.assertEqual((r.code, r.calls), (1, []))

    def test_tools_claude_script_files_are_deleted(self):
        self.record(tools={'claude': 'script'})
        exe = self.home / '.local' / 'bin' / EXE
        share = self.home / '.local' / 'share' / 'claude'
        exe.parent.mkdir(parents=True)
        exe.write_text('bin', encoding='utf-8')
        (share / 'versions').mkdir(parents=True)
        r = self.uninstall_run(FakeClaude(), answers=['n', 'remove'])
        self.assertEqual((exe.exists(), share.exists(), r.calls), (False, False, []))
        self.assertIn(f'Removed: {exe}.', r.out)

    def test_mise_python_in_use_is_only_shown(self):
        self.record(tools={'mise_tools': True, 'mise': 'brew'})
        env = {**self.env, 'MISE_DATA_DIR': str(self.tmp / 'mise')}
        exe = self.tmp / 'mise' / 'installs' / 'python' / '3.14' / 'bin' / 'python'
        with mock.patch.object(uninstall_tools.sys, 'executable', str(exe)):
            r = self.uninstall_run(FakeClaude(), answers=['n', 'remove'], env=env)
        self.assertEqual(r.calls, [])
        self.assertIn('Run this after Solis finishes (it uses that Python right now): mise unuse -g node@26 python@3.14', r.out)
        self.assertIn('Run this after Solis finishes (it uses that Python right now): brew uninstall mise', r.out)

    def test_bad_settings_keeps_solis_folder(self):
        self.make_solis()
        self.record(plugins=['solis@legion'], floor_rules=floor.floor_rules())
        self.write_settings('{not json')
        fake = FakeClaude(plugins=['solis@legion'])
        r = self.uninstall_run(fake, all_=True)
        self.assertEqual(r.code, 1)
        self.assertIn('Could not: change your Claude settings', r.out)
        self.assertIn('The Solis folder is kept so a second run can finish.', r.out)
        self.assertIn('Removed: plugin solis@legion.', r.out)
        self.assertEqual(fake.mutations[0][1:3], ['plugin', 'uninstall'])
        self.assertTrue((self.solis / 'app' / 'VERSION').exists())
        self.assertEqual((self.claude / 'settings.json').read_text(encoding='utf-8'), '{not json')


if __name__ == '__main__':
    unittest.main()
