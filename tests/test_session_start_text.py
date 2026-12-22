"""The session start text for each install state: full setup, plugin only, cloud, a broken profile and a profile."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

from installer.command import SCRIPT_MARK

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'session-rules.py'
LENGTH_BUDGET = 5700  # characters of the installed start text without a profile, the budget test_session_rules also checks
PLUGIN_ONLY_BUDGET = 6300  # the plugin-only text holds the installer path, whose length varies; Claude Code's hook limit is 10,000
CLOUD_NOTE = "Legion's answers are not saved in this cloud session"
BASH_LINE = 'Run `legion` commands with the Bash tool.'  # said exactly when Claude needs the legion function


def installer_line():
    """The installer command the plugin-only text names, as session-rules.py builds it for this OS."""
    if os.name == 'nt':
        return f'powershell -ExecutionPolicy Bypass -File "{ROOT / "install.ps1"}"'
    return f'sh "{ROOT / "install.sh"}"'


class StartText(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.legion, self.bin, self.claude = tmp / 'legion', tmp / 'bin', tmp / 'claude'
        self.envfile = tmp / 'env.sh'  # the file Claude sources at each Bash call
        self.legion.mkdir()

    def installed(self):
        """The full setup: a legion command the installer wrote into the (temp) bin folder."""
        self.bin.mkdir(parents=True, exist_ok=True)
        for name in ('legion', 'legion.cmd'):  # legion.cmd is what Windows finds on PATH
            (self.bin / name).write_text(f'#!/bin/sh\n# {SCRIPT_MARK}\n', encoding='utf-8')
            (self.bin / name).chmod(0o755)

    def start(self, remote=None, path=None, env_file=True):
        """The additionalContext of one SessionStart run. The developer's own cloud flag and env file never leak in."""
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_REMOTE', 'CLAUDE_ENV_FILE')}
        env.update({'LEGION_HOME': str(self.legion), 'LEGION_BIN': str(self.bin), 'CLAUDE_CONFIG_DIR': str(self.claude),
                    'CLAUDE_PROJECT_DIR': str(self.legion / 'project'), 'LEGION_NO_UPDATE_CHECK': '1'})
        if env_file:
            env['CLAUDE_ENV_FILE'] = str(self.envfile)
        if remote is not None:
            env['CLAUDE_CODE_REMOTE'] = remote
        if path is not None:  # the folder of the installer's command is (or is not) on PATH
            env['PATH'] = path
        r = subprocess.run([sys.executable, str(HOOK)], input=b'{}', capture_output=True, timeout=60, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)['hookSpecificOutput']['additionalContext']

    def profile(self, **data):
        (self.legion / 'profile.json').write_text(json.dumps(data), encoding='utf-8')

    def test_installed_on_path_gets_the_short_nudge_and_no_bash_line(self):
        self.installed()
        text = self.start(path=str(self.bin) + os.pathsep + os.environ.get('PATH', ''))
        self.assertIn('Legion is not set up yet', text)
        self.assertNotIn('Only the Legion plugin is installed', text)
        self.assertNotIn(BASH_LINE, text)  # Claude finds the command on PATH, no function needed
        self.assertNotIn(CLOUD_NOTE, text)

    def test_installed_off_path_needs_the_bash_line(self):
        self.installed()
        self.assertIn(BASH_LINE, self.start(path=os.path.dirname(sys.executable)))

    def test_bash_line_is_said_with_a_profile_in_cloud_and_with_a_broken_profile(self):
        self.profile(agent_name='Ava', address='boss', plan='pro', lite=False)
        self.assertIn(BASH_LINE, self.start(path=os.path.dirname(sys.executable)))
        self.assertIn(BASH_LINE, self.start(remote='true', path=os.path.dirname(sys.executable)))
        (self.legion / 'profile.json').write_text('{bad', encoding='utf-8')
        self.assertIn(BASH_LINE, self.start(path=os.path.dirname(sys.executable)))
        self.assertIn(BASH_LINE, self.start(remote='true', path=os.path.dirname(sys.executable)))

    def test_bash_line_is_not_said_without_an_env_file_to_hold_the_function(self):
        self.assertNotIn(BASH_LINE, self.start(env_file=False))  # the function needs CLAUDE_ENV_FILE to exist at all
        self.installed()
        self.assertNotIn(BASH_LINE, self.start(path=os.path.dirname(sys.executable), env_file=False))

    def test_bash_line_is_not_said_when_the_command_is_on_path_with_a_profile(self):
        self.installed()
        self.profile(agent_name='Ava', address='boss', plan='pro', lite=False)
        text = self.start(path=str(self.bin) + os.pathsep + os.environ.get('PATH', ''))
        self.assertNotIn(BASH_LINE, text)
        self.assertIn('Your name is Ava.', text)

    def test_plugin_only_names_the_installer_and_the_bash_tool(self):
        text = self.start()
        self.assertIn('Legion is not set up yet', text)
        self.assertIn('Tell the user once, in plain words: Only the Legion plugin is installed.', text)
        self.assertIn('To add it, they run this in their own terminal: ' + installer_line() + '.', text)
        self.assertIn('Run `legion` commands with the Bash tool.', text)

    def test_plugin_only_start_text_within_length_budget(self):
        self.assertLessEqual(len(self.start()), PLUGIN_ONLY_BUDGET)

    def test_cloud_gets_no_nudge_and_points_to_the_docs(self):
        text = self.start(remote='true')
        self.assertIn(CLOUD_NOTE, text)
        self.assertIn('docs/cloud.md', text)
        self.assertNotIn('Legion is not set up yet', text)

    def test_cloud_wins_over_plugin_only(self):
        text = self.start(remote='true')
        self.assertNotIn('Only the Legion plugin is installed', text)
        self.assertNotIn(installer_line(), text)

    def test_cloud_with_the_full_setup_is_still_cloud(self):
        self.installed()
        text = self.start(remote='true')
        self.assertIn(CLOUD_NOTE, text)
        self.assertNotIn('Legion is not set up yet', text)

    def test_only_the_exact_value_true_is_cloud(self):
        for remote in ('false', '1', 'TRUE', ''):
            text = self.start(remote=remote)
            self.assertIn('Legion is not set up yet', text, remote)
            self.assertNotIn(CLOUD_NOTE, text, remote)

    def test_broken_profile_says_it_could_not_be_read(self):
        (self.legion / 'profile.json').write_text('{bad', encoding='utf-8')
        text = self.start()
        self.assertIn('The Legion profile could not be read.', text)
        self.assertNotIn('Legion is not set up yet', text)
        self.assertNotIn('Only the Legion plugin is installed', text)

    def test_with_profile_gives_identity_and_no_setup_lines(self):
        self.profile(agent_name='Ava', user_name='Sam', address='boss', plan='pro', lite=False)
        text = self.start()
        self.assertIn("Your name is Ava. The user's name is Sam. Call the user boss.", text)
        self.assertNotIn('Legion is not set up yet', text)
        self.assertNotIn('Only the Legion plugin is installed', text)

    def test_with_profile_in_cloud_keeps_identity_and_no_cloud_note(self):
        self.profile(agent_name='Ava', address='boss', plan='pro', lite=False)
        text = self.start(remote='true')
        self.assertIn('Your name is Ava. Call the user boss.', text)
        self.assertNotIn(CLOUD_NOTE, text)


if __name__ == '__main__':
    unittest.main()
