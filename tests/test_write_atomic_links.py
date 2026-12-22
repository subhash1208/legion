"""installer.floor.write_atomic: a user's settings file is written through a symlink; Legion's state never follows one."""
import os, stat, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from installer import floor  # noqa: E402
from tmpdir import TempDir  # noqa: E402


class WriteAtomicLinks(unittest.TestCase):
    def setUp(self):
        tmp = TempDir(prefix='_atomic_')
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.addCleanup(os.umask, os.umask(0o022))  # a fixed umask, so new-file modes do not depend on the runner

    def link(self, target, name):
        path = self.dir / name
        try:
            os.symlink(str(target), str(path))
        except (OSError, NotImplementedError) as exc:  # Windows without developer mode, or no symlink support
            self.skipTest(f'symlinks unavailable here: {exc}')
        return path

    def test_user_file_write_goes_through_symlink(self):
        target = self.dir / 'real-settings.json'
        target.write_text('{}', encoding='utf-8')
        link = self.link(target, 'settings.json')
        floor.write_atomic(link, '{"a": 1}\n', user_file=True)
        self.assertTrue(link.is_symlink())
        self.assertEqual(target.read_text(encoding='utf-8'), '{"a": 1}\n')

    def test_user_file_write_keeps_the_existing_mode(self):
        if os.name == 'nt': self.skipTest('POSIX file modes')
        target = self.dir / 'profile'
        target.write_text('export X=1\n', encoding='utf-8')
        os.chmod(target, 0o640)
        floor.write_atomic(self.link(target, 'profile-link'), 'export X=2\n', user_file=True)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)

    def test_new_user_file_gets_a_normal_mode_not_0600(self):
        if os.name == 'nt': self.skipTest('POSIX file modes')
        path = self.dir / 'new-settings.json'
        floor.write_atomic(path, '{}\n', user_file=True)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)

    def test_state_file_symlink_is_replaced_and_outside_file_untouched(self):
        outside = self.dir / 'outside.txt'
        outside.write_text('keep me', encoding='utf-8')
        state = self.link(outside, 'update-check.json')
        floor.write_atomic(state, '{"checked": 1}\n')  # Legion's own state: user_file left off
        self.assertFalse(state.is_symlink())
        self.assertEqual(state.read_text(encoding='utf-8'), '{"checked": 1}\n')
        self.assertEqual(outside.read_text(encoding='utf-8'), 'keep me')


if __name__ == '__main__':
    unittest.main()
