"""Name answers: hidden and control characters are refused, real names pass, and every entry point says the same thing."""
import io, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from test_installer_e2e import Fake  # noqa: E402
from installer import legion_cli, profile  # noqa: E402
from installer import main as installer_main  # noqa: E402
from installer.ui import Ui  # noqa: E402

RULE = 'must be 1 to 40 characters, without <, > or hidden characters'
HIDDEN = ['Ava\x7f', 'Ava\x85Lee', 'Ava\u2028Lee', 'Ava\u2029Lee', 'Ava\u202eLee', 'Ava\u200bLee', 'Ava\u00a0Lee']
REAL = ['Zoë', 'Ἀνδρέας', '李雷', "O'Neil", 'Ava Lee', 'Ana-Maria', 'Ünal']


class ProfileText(unittest.TestCase):
    def test_text_refuses_hidden_and_bidi_characters(self):
        for value in HIDDEN:
            with self.subTest(value=ascii(value)), self.assertRaisesRegex(ValueError, 'hidden characters'):
                profile.FIELDS['agent_name'](value)

    def test_text_refuses_non_string_values(self):
        for value in (5, None, ['Ava']):
            with self.subTest(value=value), self.assertRaises(ValueError):
                profile.FIELDS['user_name'](value)

    def test_text_accepts_real_names(self):
        for value in REAL:
            with self.subTest(value=value):
                self.assertEqual(profile.FIELDS['agent_name'](value), value)

    def test_same_message_through_profile_set_and_installer(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name) / 'legion'
        out = io.StringIO()
        with redirect_stdout(out):
            code = legion_cli.main(['profile', 'set', 'agent_name=Ava\u2028Lee'], env={'LEGION_HOME': str(home)},
                                   stdin=io.StringIO())
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), f'agent_name {RULE}.\n')
        lines = []
        ui = Ui(True, False, out=lines.append, read=lambda _: self.fail('prompted'))
        code = installer_main.main(['--cloud', '--profile', 'agent_name=Ava\u2028Lee'], runner=Fake(node='v22.11.0'),
                                   ui=ui, env={'LEGION_HOME': str(home), 'PATH': ''})
        self.assertEqual((code, lines), (1, [f'Problem: agent_name {RULE}.']))
        self.assertFalse(home.exists())


if __name__ == '__main__':
    unittest.main()
