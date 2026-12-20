import io, json, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from installer import legion_cli

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = 'Commands: legion profile, legion security, legion machine, legion update. All of them: legion --help'


class Tty(io.StringIO):
    def isatty(self):
        return True


def cli(home, *argv, env=None, stdin=None):
    out = io.StringIO()
    with redirect_stdout(out):
        code = legion_cli.main(list(argv), env={'LEGION_HOME': str(home), **(env or {})}, stdin=stdin or Tty())
    return code, out.getvalue()


class LegionCli(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())

    def test_set_and_show(self):
        self.assertEqual(cli(self.home, 'profile', 'set', 'agent_name=Ava', 'address=boss', 'plan=max')[0], 0)
        code, out = cli(self.home, 'profile')
        self.assertEqual(code, 0)
        for text in ('Ava', 'boss', 'max'):
            self.assertIn(text, out)
        self.assertEqual(json.loads((self.home / 'profile.json').read_text(encoding='utf-8'))['schema'], 1)

    def test_rejects_unknown_field_and_bad_value(self):
        cli(self.home, 'profile', 'set', 'plan=pro')
        before = (self.home / 'profile.json').read_bytes()
        code, out = cli(self.home, 'profile', 'set', 'plan=team')
        self.assertEqual(code, 2)
        self.assertIn('plan must be pro or max', out)
        self.assertEqual(cli(self.home, 'profile', 'set', 'colour=x')[0], 2)
        self.assertEqual(cli(self.home, 'profile', 'set', 'novalue')[0], 2)
        self.assertEqual((self.home / 'profile.json').read_bytes(), before)

    def test_no_profile_yet(self):
        code, out = cli(self.home, 'profile')
        self.assertEqual(code, 0)  # not set up yet is a normal state, not an error
        self.assertIn('/legion:start', out)

    def test_invalid_file_is_reported_not_crashed(self):
        (self.home / 'profile.json').write_text('{bad', encoding='utf-8')
        code, out = cli(self.home, 'profile')
        self.assertEqual(code, 1)
        self.assertIn('could not be read', out)
        self.assertIn('legion profile set', out)
        # set repairs it
        self.assertEqual(cli(self.home, 'profile', 'set', 'plan=pro')[0], 0)
        self.assertEqual(cli(self.home, 'profile')[0], 0)

    def test_apply_uses_the_profile_plan(self):
        claude = Path(tempfile.mkdtemp())
        env = {'CLAUDE_CONFIG_DIR': str(claude)}
        self.assertEqual(cli(self.home, 'apply', env=env)[0], 0)  # no profile yet: Pro
        self.assertIn('model: claude-haiku-5-5', (claude / 'agents' / 'legion-implementer.md').read_text(encoding='utf-8'))
        cli(self.home, 'profile', 'set', 'plan=max')
        code, out = cli(self.home, 'apply', env=env)
        self.assertIn('Max plan', out)
        self.assertIn('model: claude-sonnet-5-5', (claude / 'agents' / 'legion-implementer.md').read_text(encoding='utf-8'))
        self.assertIn('nothing changed', cli(self.home, 'apply', env=env)[1])

    def test_bare_run_points_to_help(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = legion_cli.main(['run'], env={})
        self.assertEqual(code, 2)
        self.assertIn('legion run --help', err.getvalue())

    def test_bare_legion_without_profile_shows_setup_and_commands(self):
        code, out = cli(self.home)
        self.assertEqual(code, 0)
        self.assertIn(legion_cli.NO_PROFILE, out)
        self.assertIn(COMMANDS, out)

    def test_bare_legion_with_profile_shows_answers_and_commands(self):
        cli(self.home, 'profile', 'set', 'agent_name=Ava', 'address=boss', 'plan=max')
        code, out = cli(self.home)
        self.assertEqual(code, 0)
        self.assertIn("Agent's name: Ava", out)
        self.assertIn(COMMANDS, out)
        self.assertNotIn(legion_cli.NO_PROFILE, out)

    def test_profile_shows_your_name_only_when_set(self):
        cli(self.home, 'profile', 'set', 'agent_name=Ava', 'user_name=Sam', 'address=boss', 'plan=pro')
        self.assertIn('Your name: Sam', cli(self.home, 'profile')[1])
        other = Path(tempfile.mkdtemp())
        cli(other, 'profile', 'set', 'agent_name=Ava', 'address=boss', 'plan=pro')
        self.assertNotIn('Your name', cli(other, 'profile')[1])

    def test_version_prints_the_plugin_version(self):
        version = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
        code, out = cli(self.home, '--version')
        self.assertEqual(code, 0)
        self.assertEqual(out, f'Legion {version}\n')

    def test_version_without_plugin_json_says_unknown(self):
        with mock.patch.object(legion_cli, 'PLUGIN_ROOT', self.home):  # no .claude-plugin/plugin.json here
            code, out = cli(self.home, '--version')
        self.assertEqual(code, 0)
        self.assertEqual(out, 'Legion (unknown version)\n')

    def test_from_claude(self):
        self.assertTrue(legion_cli.from_claude({'CLAUDE_CODE_CHILD_SESSION': '1'}, Tty()))
        self.assertTrue(legion_cli.from_claude({'CLAUDECODE': '1'}, Tty()))
        self.assertTrue(legion_cli.from_claude({'CLAUDECODE': ''}, Tty()))
        self.assertTrue(legion_cli.from_claude({}, io.StringIO()))
        self.assertTrue(legion_cli.from_claude({}, None))
        self.assertFalse(legion_cli.from_claude({}, Tty()))


if __name__ == '__main__':
    unittest.main()
