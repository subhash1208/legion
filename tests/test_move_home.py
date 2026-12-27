"""B1, B2 and M5-M7: moving an old ~/.legion folder to ~/.solis. Temp folders only; HOME is patched for every call."""
import json, os, shutil, stat, tempfile, unittest
from pathlib import Path
from unittest import mock

from installer import move_home
from link_support import make_link
from old_install_support import LEGION_HOME_FILES, isolated_home, old_home, snapshot

DONE = ('Copied your settings from ~/.legion to ~/.solis. The old folder is kept. '
        'Chats that are already open still use it, so close them.')
BOTH_OWN = 'Solis already has settings in ~/.solis, so nothing was copied from ~/.legion.'
VERSION = json.loads(move_home.PLUGIN_JSON.read_text(encoding='utf-8'))['version']


def without_mark(folder):
    """The folder's files without the version record the copy adds."""
    return {k: v for k, v in snapshot(folder).items() if k != move_home.MARK}


class MoveHome(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.legion, self.solis = self.home / '.legion', self.home / '.solis'
        self.copy = self.home / '.solis.new-from-legion'
        patcher = isolated_home(self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def move(self, env=None, dry_run=False):
        return move_home.move({} if env is None else env, dry_run)

    def test_copies_old_home_and_keeps_the_old_folder_byte_for_byte(self):
        old_home(self.legion)
        before = snapshot(self.legion)
        self.assertEqual(self.move(), DONE)
        self.assertEqual(without_mark(self.solis), before)
        self.assertEqual(snapshot(self.legion), before)
        self.assertFalse(self.copy.exists())

    def test_copy_records_the_plugin_version_in_a_marker_file(self):
        old_home(self.legion)
        self.move()
        self.assertEqual((self.solis / move_home.MARK).read_text(encoding='utf-8').strip(), VERSION)

    def test_dry_run_says_what_it_would_do_and_writes_nothing(self):
        old_home(self.legion)
        self.assertEqual(self.move(dry_run=True), 'Would copy your settings from ~/.legion to ~/.solis.')
        self.assertFalse(self.solis.exists())

    def test_nothing_to_do_cases_return_empty_line_and_touch_nothing(self):
        old_home(self.legion)
        cases = {'custom home': {'SOLIS_HOME': str(self.home / 'x')}, 'legacy custom home': {'LEGION_HOME': str(self.home / 'y')}}
        for name, env in cases.items():
            with self.subTest(name):
                self.assertEqual(self.move(env), '')
        self.assertFalse(self.solis.exists())

    def test_old_folder_that_is_not_ours_is_left_alone(self):
        self.legion.mkdir()
        (self.legion / 'memory.jsonl').write_text('{}', encoding='utf-8')  # no own file in it
        self.assertEqual(self.move(), '')
        self.assertFalse(self.solis.exists())

    def test_own_solis_without_the_record_says_so_and_changes_nothing(self):
        old_home(self.legion)
        old_home(self.solis)
        before = snapshot(self.solis)
        self.assertEqual(self.move(), BOTH_OWN)
        self.assertEqual(snapshot(self.solis), before)

    def test_own_solis_with_the_record_is_left_alone(self):
        old_home(self.legion)
        old_home(self.solis)
        (self.solis / move_home.MARK).write_text('0.9.0\n', encoding='utf-8')
        before = snapshot(self.solis)
        self.assertEqual(self.move(), '')
        self.assertEqual(snapshot(self.solis), before)

    def test_pending_is_true_only_when_a_move_would_copy(self):
        old_home(self.legion)
        self.assertTrue(move_home.pending({}))
        self.assertFalse(move_home.pending({'SOLIS_HOME': str(self.home / 'x')}))
        old_home(self.solis)
        self.assertFalse(move_home.pending({}))

    def test_foreign_solis_folder_is_left_alone(self):
        old_home(self.legion)
        self.solis.mkdir()
        (self.solis / 'notes.txt').write_text('mine', encoding='utf-8')
        before = snapshot(self.solis)
        self.assertEqual(self.move(), 'The folder ~/.solis already exists and is not Solis\'s, so your settings stay in ~/.legion.')
        self.assertEqual(snapshot(self.solis), before)
        self.assertFalse(self.copy.exists())

    def test_empty_solis_folder_is_replaced(self):
        old_home(self.legion)
        self.solis.mkdir()
        self.assertTrue(self.move().startswith('Copied your settings'))
        self.assertEqual(without_mark(self.solis), snapshot(self.legion))

    def test_leftover_copy_with_the_same_name_is_replaced(self):
        old_home(self.legion)
        self.copy.mkdir()
        (self.copy / 'junk').write_text('old run', encoding='utf-8')
        self.assertTrue(self.move().startswith('Copied your settings'))
        self.assertEqual(without_mark(self.solis), snapshot(self.legion))

    def test_run_twice_second_run_does_nothing(self):
        old_home(self.legion)
        self.move()
        self.assertEqual(self.move(), '')

    def test_disk_error_half_way_removes_the_copy_and_keeps_the_old_folder(self):
        old_home(self.legion)
        before = snapshot(self.legion)

        def half_copy(src, dst, **kwargs):
            Path(dst).mkdir()
            (Path(dst) / 'security.json').write_text('{"mode": "man', encoding='utf-8')
            raise OSError('disk full')
        with mock.patch.object(move_home.shutil, 'copytree', half_copy):
            line = self.move()
        self.assertEqual(line, 'Could not copy your settings to ~/.solis (disk full), so Solis keeps using ~/.legion. '
                               'Run the installer again to retry.')
        self.assertFalse(self.solis.exists())
        self.assertFalse(self.copy.exists())
        self.assertEqual(snapshot(self.legion), before)

    def test_copy_that_differs_from_the_old_file_is_refused(self):
        old_home(self.legion)

        def corrupt(src, dst, **kwargs):  # writes the copy by hand: shutil.copytree is the patched name here
            for name, text in LEGION_HOME_FILES.items():
                (Path(dst) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(dst) / name).write_bytes(('/other' if name == 'python' else text).encode('utf-8'))
        with mock.patch.object(move_home.shutil, 'copytree', corrupt):
            self.assertIn('python was not copied intact', self.move())
        self.assertFalse(self.solis.exists())
        self.assertFalse(self.copy.exists())

    def test_shutil_error_shows_only_the_first_reason_in_200_characters(self):  # M6
        old_home(self.legion)
        errors = [(f'src{i}', f'dst{i}', f'reason {i} ' + 'y' * 300) for i in range(5)]
        with mock.patch.object(move_home.shutil, 'copytree', side_effect=shutil.Error(errors)):
            line = self.move()
        cut = ('reason 0 ' + 'y' * 300)[:200]
        self.assertEqual(line, f'Could not copy your settings to ~/.solis ({cut}), so Solis keeps using ~/.legion. '
                               'Run the installer again to retry.')
        self.assertNotIn('reason 1', line)

    def test_long_os_error_text_is_cut_to_200_characters(self):  # M6
        old_home(self.legion)
        with mock.patch.object(move_home.shutil, 'copytree', side_effect=OSError(28, 'z' * 500)):
            line = self.move()
        self.assertIn(f'({"z" * 200}), so Solis', line)
        self.assertNotIn('z' * 201, line)

    def test_leftover_link_is_removed_and_its_target_is_untouched(self):  # M7
        old_home(self.legion)
        target = self.home / 'elsewhere'
        make_link(self, self.copy, target)
        (target / 'keep.txt').write_text('mine', encoding='utf-8')
        before = snapshot(target)
        self.assertTrue(self.move().startswith('Copied your settings'))
        self.assertEqual(snapshot(target), before)
        self.assertEqual(without_mark(self.solis), snapshot(self.legion))

    def test_read_only_files_in_a_leftover_copy_are_removed(self):  # M7
        old_home(self.legion)
        self.copy.mkdir()
        locked = self.copy / 'locked.json'
        locked.write_text('{}', encoding='utf-8')
        os.chmod(locked, stat.S_IREAD)
        self.assertTrue(self.move().startswith('Copied your settings'))
        self.assertFalse(self.copy.exists())
        self.assertEqual(without_mark(self.solis), snapshot(self.legion))

    def test_clear_readonly_never_changes_the_mode_of_a_link(self):  # M7
        target = self.home / 'target.txt'
        target.write_text('x', encoding='utf-8')
        link = self.home / 'link.txt'
        try:
            os.symlink(target, link)
        except OSError as e:
            self.skipTest(f'no symlink rights here: {e}')
        func = mock.Mock()
        with mock.patch.object(move_home.os, 'chmod') as chmod:
            move_home._clear_readonly(func, str(link), None)
        chmod.assert_not_called()
        func.assert_called_once_with(str(link))


if __name__ == '__main__':
    unittest.main()
