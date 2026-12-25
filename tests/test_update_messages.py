"""B3: what the user is told about updating, missing helpers and the terminal-only commands. Temp folders only."""
import io, json, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

from installer import companions, legion_cli, security, update_check

ASK = 'To update, ask Claude to update Legion, or run legion update in your own terminal.'
PLAIN = 'To update, run legion update in your own terminal.'
REMOTE = 'Away from your computer? A remote desktop app lets you reach its terminal.'
ROOT = Path(__file__).resolve().parents[1]


class Messages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def notice(self, installed):
        plugin, home = self.tmp / 'plugin', Path(tempfile.mkdtemp(dir=self.tmp))
        for folder in (plugin / '.claude-plugin', plugin / 'installer' / 'data', home / 'app'):
            folder.mkdir(parents=True, exist_ok=True)
        (plugin / '.claude-plugin' / 'plugin.json').write_text('{"version": "0.8.0"}', encoding='utf-8')
        (plugin / 'installer' / 'data' / 'plugins.json').write_text('{"legion_marketplace_source": "subhash1208/legion"}', encoding='utf-8')
        if installed is not None:
            (home / 'app' / 'VERSION').write_bytes(installed)
        line, = update_check.check(plugin, home, {}, now=1e6, fetch=lambda url: '{"version": "0.9.0"}')
        return line

    def test_update_notice_offers_claude_only_from_0_8_0(self):
        for installed in (b'0.8.0\r\n', b'0.10.0'):
            with self.subTest(installed=installed):
                self.assertIn(ASK, self.notice(installed))
        for installed in (None, b'0.7.9', b'garbage', b'\xff\xfe', b''):
            with self.subTest(installed=installed):
                line = self.notice(installed)
                self.assertIn(PLAIN, line)
                self.assertNotIn('ask Claude', line)

    def test_missing_helper_says_claude_can_add_it_after_a_yes(self):
        (self.tmp / 'plugins').mkdir()
        (self.tmp / 'plugins' / 'installed_plugins.json').write_text(json.dumps({'plugins': {'legion@legion': [{'scope': 'user'}]}}), encoding='utf-8')
        line, = companions.check(ROOT, self.tmp, self.tmp)
        self.assertIn('You can add them after they say yes, or they can run these themselves', line)

    def test_refused_loosening_and_the_security_step_name_a_remote_desktop(self):
        security.write_record(self.tmp, 'manual')
        code, text = security.change(self.tmp, self.tmp / 'claude', 'automatic', from_claude=True, kind='linux')
        self.assertEqual(code, 3)
        self.assertTrue(text.endswith(REMOTE), text)
        self.assertTrue(security.LATER.endswith(REMOTE))
        self.assertEqual(security.read_record(self.tmp)['mode'], 'manual')

    def test_update_help_offers_claude_and_uninstall_help_does_not(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            legion_cli.parse(['--help'])
        text = ' '.join(out.getvalue().split())
        self.assertIn('(ask Claude, or run it in your own terminal)', text)
        self.assertIn('remove what Legion installed (run it in your own terminal)', text)


if __name__ == '__main__':
    unittest.main()
