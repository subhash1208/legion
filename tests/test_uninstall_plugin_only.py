"""legion uninstall from a plugin-only install (no installed.json, no legion command): plugin, main model, agents and folder go."""
import io, json, sys, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import Sandbox, Tty  # noqa: E402
from fake_claude import FakeClaude  # noqa: E402
from installer import floor, legion_cli  # noqa: E402
from installer.routing_apply import MARKER  # noqa: E402

OPUS = 'claude-opus-5-6'


class PluginOnlyUninstall(Sandbox):
    def plugin_only_install(self):
        self.legion.mkdir()
        (self.legion / 'applied.json').write_text(json.dumps({'plan': 'max', 'version': '0.3.0', 'main_model': OPUS,
                                                              'main_effort': 'medium'}), encoding='utf-8')
        (self.legion / 'projects.json').write_text('{"version": 1, "folders": {}}', encoding='utf-8')
        self.write_settings({'model': OPUS, 'modelSettings': {OPUS: {'effortLevel': 'medium'}}, 'theme': 'dark'})
        self.add_agent('legion-reviewer.md', f'---\nname: legion-reviewer\n---\n{MARKER} plan=max source=reviewer version=0.3.0; rewritten -->\n')
        self.add_agent('reviewer.md', '# my own reviewer\n')
        return FakeClaude(plugins=['legion@legion'], marketplaces=['legion'])

    def run_cli(self, fake, *argv):
        out = io.StringIO()
        with mock.patch('installer.runner.Runner.run', lambda self_, cmd, **kw: fake.run(cmd, **kw)), \
                mock.patch.object(legion_cli, 'confirm', return_value=True), redirect_stdout(out):
            code = legion_cli.main(['uninstall', *argv], env=self.env, stdin=Tty())
        return code, out.getvalue()

    def test_plugin_only_state_is_removed_end_to_end(self):
        fake = self.plugin_only_install()
        code, out = self.run_cli(fake, '--all')
        self.assertEqual(code, 0, out)
        self.assertEqual(fake.mutations, [['claude', 'plugin', 'uninstall', 'legion@legion', '--scope', 'user'],
                                          ['claude', 'plugin', 'marketplace', 'remove', 'legion']])
        self.assertEqual(self.settings(), {'theme': 'dark'})
        self.assertFalse((self.claude / 'agents' / 'legion-reviewer.md').exists())
        self.assertTrue((self.claude / 'agents' / 'reviewer.md').exists())
        self.assertFalse(self.legion.exists())
        self.assertIn("Removed: Legion's folder", out)

    def test_plugin_only_keeps_matching_deny_rule_and_fork_setting(self):
        fake = self.plugin_only_install()
        rule = floor.floor_rules()[0]
        self.write_settings({'model': OPUS, 'modelSettings': {OPUS: {'effortLevel': 'medium'}}, 'theme': 'dark',
                             'permissions': {'deny': [rule]}, 'env': {'CLAUDE_CODE_FORK_SUBAGENT': '0'}})
        self.run_cli(fake, '--all')
        self.assertEqual(self.settings(), {'theme': 'dark', 'permissions': {'deny': [rule]}, 'env': {'CLAUDE_CODE_FORK_SUBAGENT': '0'}})

    def test_plugin_only_folder_with_a_foreign_entry_is_kept(self):
        fake = self.plugin_only_install()
        (self.legion / 'notes.txt').write_text('mine\n', encoding='utf-8')
        code, out = self.run_cli(fake, '--all')
        self.assertEqual(code, 0, out)
        self.assertIn(['claude', 'plugin', 'uninstall', 'legion@legion', '--scope', 'user'], fake.mutations)
        self.assertTrue((self.legion / 'notes.txt').exists() and (self.legion / 'applied.json').exists())
        self.assertIn('Left alone:', out)

    def test_plugin_only_state_second_run_finds_nothing(self):
        fake = self.plugin_only_install()
        self.run_cli(fake, '--all')
        code, out = self.run_cli(fake, '--all')
        self.assertEqual((code, out.strip()), (0, 'Legion is not installed here: nothing to remove.'))


if __name__ == '__main__':
    unittest.main()
