"""Project settings written by security change and uninstall replace a planted link; user settings follow it."""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from installer import security  # noqa: E402
from installer.uninstall import _project_security  # noqa: E402

AUTO = '{"permissions": {"defaultMode": "auto"}}\n'


class ProjectSettingsLinks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        self.outside = self.t / 'outside.json'
        self.outside.write_text(AUTO, encoding='utf-8')
        self.claude, self.legion = self.t / 'claude', self.t / 'legion'
        self.claude.mkdir()

    def link(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(str(self.outside), str(path))
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks unavailable here: {exc}')
        return path

    def test_security_change_for_a_project_replaces_the_link(self):
        proj = self.t / 'proj'
        path = self.link(proj / '.claude' / 'settings.local.json')
        code, _ = security.change(self.legion, self.claude, 'manual', from_claude=False, kind='macos', project=proj)
        self.assertEqual(code, 0)
        self.assertFalse(path.is_symlink())
        self.assertEqual(self.outside.read_text(encoding='utf-8'), AUTO)

    def test_uninstall_restores_project_settings_without_following_the_link(self):
        proj = self.t / 'proj'
        path = self.link(proj / '.claude' / 'settings.local.json')
        changed = _project_security(proj, {'permissions.defaultMode': {'before': 'acceptEdits'}})
        self.assertTrue(changed)
        self.assertFalse(path.is_symlink())
        self.assertEqual(self.outside.read_text(encoding='utf-8'), AUTO)

    def test_user_settings_change_follows_the_link(self):
        path = self.link(self.claude / 'settings.json')
        code, _ = security.change(self.legion, self.claude, 'manual', from_claude=False, kind='macos')
        self.assertEqual(code, 0)
        self.assertTrue(path.is_symlink())
        self.assertNotEqual(self.outside.read_text(encoding='utf-8'), AUTO)


if __name__ == '__main__':
    unittest.main()
