import io, json, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from installer import legion_cli, security


class Tty(io.StringIO):
    def isatty(self):
        return True


REAL_CONFIRM = legion_cli.confirm  # setUp replaces it for the other tests
CLAUDE = {'CLAUDE_CODE_CHILD_SESSION': '1', 'CLAUDECODE': '1'}


class LegionSecurity(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.home, self.claude, self.project = tmp / 'legion', tmp / 'claude', tmp / 'proj'
        self.project.mkdir()
        self.kind = mock.patch.object(security, 'detect_kind', return_value='linux')
        self.kind.start()
        self.addCleanup(self.kind.stop)
        self.yes = mock.patch.object(legion_cli, 'confirm', return_value=True)  # the person types yes
        self.yes.start()
        self.addCleanup(self.yes.stop)

    def cli(self, *argv, env=None, stdin=None):
        out = io.StringIO()
        with redirect_stdout(out):
            code = legion_cli.main(list(argv), stdin=stdin or Tty(),
                                   env={'LEGION_HOME': str(self.home), 'CLAUDE_CONFIG_DIR': str(self.claude), **(env or {})})
        return code, out.getvalue()

    def settings(self, path=None):
        return json.loads((path or self.claude / 'settings.json').read_text(encoding='utf-8'))

    def record(self):
        return security.read_record(self.home)

    def test_claude_cannot_loosen(self):
        security.write_record(self.home, 'manual')
        code, out = self.cli('security', 'automatic', env=CLAUDE)
        self.assertEqual(code, 3)
        self.assertIn('your own terminal', out)
        self.assertIn('legion security automatic', out)
        self.assertEqual(self.record()['mode'], 'manual')
        self.assertFalse((self.claude / 'settings.json').exists())
        # no terminal also counts as Claude, even without the variables
        self.assertEqual(self.cli('security', 'automatic', stdin=io.StringIO())[0], 3)

    def test_claude_can_tighten(self):
        security.write_record(self.home, 'automatic')
        code, _ = self.cli('security', 'manual', env=CLAUDE)
        self.assertEqual(code, 0)
        self.assertEqual((self.record()['mode'], self.record()['by']), ('manual', 'chat'))
        self.assertEqual(self.settings()['permissions']['defaultMode'], 'default')

    def test_unrecorded_mode_counts_as_strictest(self):
        self.assertEqual(self.cli('security', 'sandboxed', env=CLAUDE)[0], 3)
        self.assertEqual(self.cli('security', 'manual', env=CLAUDE)[0], 0)

    def test_terminal_can_loosen_and_switching_off_sandbox(self):
        security.write_record(self.home, 'sandboxed')
        self.claude.mkdir()
        (self.claude / 'settings.json').write_text(json.dumps(
            {'theme': 'dark', 'sandbox': {'enabled': True, 'autoAllowBashIfSandboxed': True}}), encoding='utf-8')
        code, _ = self.cli('security', 'automatic')
        self.assertEqual(code, 0)
        s = self.settings()
        self.assertEqual((s['permissions']['defaultMode'], s['sandbox']['enabled'], s['theme']), ('auto', False, 'dark'))
        self.assertEqual((self.record()['mode'], self.record()['by']), ('automatic', 'terminal'))

    def test_fake_record_cannot_unlock_loosening(self):
        # Claude points LEGION_HOME at a record that claims automatic; the real settings say manual
        self.claude.mkdir()
        (self.claude / 'settings.json').write_text('{"permissions": {"defaultMode": "default"}}', encoding='utf-8')
        fake = Path(tempfile.mkdtemp())
        security.write_record(fake, 'automatic')
        code, _ = self.cli('security', 'automatic', env={**CLAUDE, 'LEGION_HOME': str(fake)})
        self.assertEqual(code, 3)
        self.assertEqual(self.settings()['permissions']['defaultMode'], 'default')

    def test_project_compares_with_the_project_file(self):
        security.write_record(self.home, 'automatic')
        local = self.project / '.claude' / 'settings.local.json'
        local.parent.mkdir()
        local.write_text('{"permissions": {"defaultMode": "default"}}', encoding='utf-8')  # project is manual
        self.assertEqual(self.cli('security', 'sandboxed', '--project', str(self.project), env=CLAUDE)[0], 3)

    def test_project_file_cannot_lower_the_floor(self):
        security.write_record(self.home, 'manual')
        local = self.project / '.claude' / 'settings.local.json'
        local.parent.mkdir()
        local.write_text('{"sandbox": {"enabled": true}}', encoding='utf-8')  # project says sandboxed, user is manual
        self.assertEqual(self.cli('security', 'sandboxed', '--project', str(self.project), env=CLAUDE)[0], 3)

    def test_terminal_loosening_needs_typed_yes(self):
        security.write_record(self.home, 'manual')
        with mock.patch.object(legion_cli, 'confirm', return_value=False):
            code, out = self.cli('security', 'automatic')
        self.assertEqual(code, 3)
        self.assertEqual(self.record()['mode'], 'manual')
        with mock.patch.object(legion_cli, 'confirm', return_value=False) as asked:
            self.assertEqual(self.cli('security', 'manual')[0], 0)  # tightening needs no confirmation
            asked.assert_not_called()

    def test_confirm_without_a_terminal_is_no(self):
        with mock.patch('builtins.open', side_effect=OSError('no tty')):
            self.assertFalse(REAL_CONFIRM('loosen?'))

    def test_sandboxed_refused_on_windows(self):
        with mock.patch.object(security, 'detect_kind', return_value='windows'):
            code, out = self.cli('security', 'sandboxed')
        self.assertEqual(code, 2)
        self.assertIn('WSL2', out)

    def test_project_scope(self):
        security.write_record(self.home, 'automatic')
        code, _ = self.cli('security', 'manual', '--project', str(self.project), env=CLAUDE)
        self.assertEqual(code, 0)
        local = self.settings(self.project / '.claude' / 'settings.local.json')
        self.assertEqual(local['permissions']['defaultMode'], 'default')
        self.assertEqual(self.record()['mode'], 'automatic')  # the main mode is unchanged
        code, out = self.cli('security', 'automatic', '--project', str(self.project))
        self.assertEqual(code, 2)
        self.assertIn('only works for all projects', out)
        security.write_record(self.home, 'manual')
        self.assertEqual(self.cli('security', 'sandboxed', '--project', str(self.project), env=CLAUDE)[0], 3)

    def test_show(self):
        self.assertIn('not chosen yet', self.cli('security')[1])
        security.write_record(self.home, 'manual')
        code, out = self.cli('security')
        self.assertEqual(code, 0)
        self.assertIn('Manual', out)


if __name__ == '__main__':
    unittest.main()
