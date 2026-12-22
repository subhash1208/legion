"""legion uninstall, this machine's parts: the Windows Path, the shell profile, the command files, and Legion's folder."""
import os, random, sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import Sandbox  # noqa: E402
from installer import uninstall_local as local  # noqa: E402
from installer.command import SCRIPT_MARK  # noqa: E402

BLOCK = f'# legion: mise shims\nexport PATH="$HOME/.local/share/mise/shims:$PATH"\n# legion: end mise shims\n'
MY_FOLDER = r'D:\Home\me\.local\bin'


class FakeWinreg:
    """Stands in for the winreg module: one user Path value, or a registry that refuses to open."""
    HKEY_CURRENT_USER = 'HKCU'
    KEY_READ, KEY_SET_VALUE = 1, 2

    def __init__(self, value, fail=False):
        self.value, self.fail, self.writes = value, fail, []

    def OpenKey(self, hive, name, reserved, access):
        if self.fail: raise OSError('registry locked')
        return self

    def __enter__(self): return self

    def __exit__(self, *exc): return False

    def QueryValueEx(self, key, name): return self.value, 2

    def SetValueEx(self, key, name, reserved, kind, value):
        self.writes.append(value)
        self.value = value


class LocalParts(Sandbox):
    def test_strip_block_keeps_the_users_own_lines(self):
        text = f'alias ll=ls\n{BLOCK}export EDITOR=vi\n'
        self.assertEqual(local._strip_block(text), 'alias ll=ls\nexport EDITOR=vi\n')

    def test_strip_block_removes_exactly_the_block_for_any_surrounding_lines(self):
        # property: stripping the block returns the surrounding lines unchanged (seeded, stdlib only: no PBT dependency)
        rng = random.Random(20261221)
        words = ['alias x=1', '', 'export A=b', '  # note', 'echo "legion"', 'PATH=$PATH:/x']
        for _ in range(300):
            pre, body, post = ([rng.choice(words) for _ in range(rng.randint(0, 5))] for _ in range(3))
            text = ''.join(f'{line}\n' for line in pre) + f'{local.MARK}\n' + ''.join(f'{line}\n' for line in body)
            text += f'{local.END}\n' + ''.join(f'{line}\n' for line in post)
            self.assertEqual(local._strip_block(text), ''.join(f'{line}\n' for line in [*pre, *post]), text)

    def test_strip_block_without_a_block_or_with_reversed_markers_is_none(self):
        self.assertIsNone(local._strip_block('alias ll=ls\n'))
        self.assertIsNone(local._strip_block(f'{local.END}\n{local.MARK}\n'))

    def test_profile_block_is_removed(self):
        prof = self.tmp / '.profile'
        prof.write_text(f'alias ll=ls\n{BLOCK}', encoding='utf-8')
        lines = local._profile(prof)
        self.assertEqual(prof.read_text(encoding='utf-8'), 'alias ll=ls\n')
        self.assertEqual(lines, [f'Removed: the Legion block from {prof}.'])

    def test_profile_without_block_is_left(self):
        prof = self.tmp / '.profile'
        prof.write_text('alias ll=ls\n', encoding='utf-8')
        self.assertEqual(local._profile(prof), [f"Left: {prof} (Legion's block is not in it any more)."])

    def test_profile_unreadable_is_reported(self):
        prof = self.tmp / 'profile-dir'
        prof.mkdir()
        self.assertTrue(local._profile(prof)[0].startswith('Could not: remove the Legion block from'))

    @unittest.skipUnless(os.name != 'nt', 'the shell profile is only used on Linux and macOS')
    def test_path_part_is_the_profile_block_on_posix(self):
        prof = self.tmp / '.profile'
        prof.write_text(BLOCK, encoding='utf-8')
        part = local.path_part({'tools': {'profile': str(prof)}})
        self.assertEqual(part.key, 'path')
        self.assertIsNone(local.path_part({'tools': {'profile': str(self.tmp / 'missing')}}))

    @unittest.skipUnless(os.name == 'nt', 'the user Path is only edited on Windows')
    def test_path_part_is_the_user_path_on_windows(self):
        part = local.path_part({'tools': {'user_path': [MY_FOLDER]}})
        self.assertEqual((part.key, part.label), ('path', 'The folders Legion added to your Windows Path (1)'))
        self.assertIsNone(local.path_part({'tools': {'profile': str(self.tmp / '.profile')}}))

    @unittest.skipUnless(os.name != 'nt', 'the user Path is only edited on Windows')
    def test_user_path_entries_are_ignored_off_windows(self):
        self.assertIsNone(local.path_part({'tools': {'user_path': [MY_FOLDER]}}))

    def test_user_path_drops_only_legion_folders(self):
        fake = FakeWinreg(r'C:\Tools;D:\Home\me\.local\bin;D:\x')
        with mock.patch.dict(sys.modules, {'winreg': fake}):
            lines = local._user_path([MY_FOLDER])
        self.assertEqual(lines, ['Removed: 1 folder(s) from your Windows Path.'])
        self.assertEqual(fake.writes, [r'C:\Tools;D:\x'])

    def test_user_path_without_legion_folders_is_left_alone(self):
        fake = FakeWinreg(r'C:\Tools;D:\x')
        with mock.patch.dict(sys.modules, {'winreg': fake}):
            lines = local._user_path([MY_FOLDER])
        self.assertEqual((lines, fake.writes), (['Left: your Windows Path (the Legion folders are not in it).'], []))

    def test_user_path_registry_error_is_reported(self):
        with mock.patch.dict(sys.modules, {'winreg': FakeWinreg('x', fail=True)}):
            lines = local._user_path([MY_FOLDER])
        self.assertEqual(lines, ['Could not: change your Windows Path (registry locked). '
                                 'Remove the Legion folders from it by hand.'])

    def test_script_file_is_deleted(self):
        script = self.bin / 'legion'
        self.bin.mkdir()
        script.write_text(f'# {SCRIPT_MARK}\n', encoding='utf-8')
        self.assertEqual(local._delete_script(script), f'Removed: {script}.')
        self.assertFalse(script.exists())

    @unittest.skipUnless(os.name != 'nt', 'legion.cmd is only written on Windows')
    def test_cmd_shim_is_deleted_directly_off_windows(self):
        self.bin.mkdir()
        script = self.bin / 'legion.cmd'
        script.write_text(f'@echo off\r\nrem {SCRIPT_MARK}\r\n', encoding='utf-8')
        self.assertEqual(local._delete_script(script), f'Removed: {script}.')
        self.assertFalse(script.exists())

    @unittest.skipUnless(os.name == 'nt', 'the batch file is deleted after it exits, only on Windows')
    def test_cmd_shim_is_deleted_by_a_detached_process_on_windows(self):
        self.bin.mkdir()
        script = self.bin / 'legion.cmd'
        script.write_text(f'@echo off\r\nrem {SCRIPT_MARK}\r\n', encoding='utf-8')
        with mock.patch.object(local.subprocess, 'Popen') as popen:
            line = local._delete_script(script)
        self.assertTrue(script.exists())  # not deleted while this process still runs
        self.assertEqual(popen.call_args.args[0], f'cmd /c ping -n 3 127.0.0.1 >nul & del /f /q "{script}"')
        self.assertEqual(popen.call_args.kwargs['creationflags'], local.DETACHED | local.NEW_GROUP)
        self.assertEqual(line, f'Removed: {script} (it goes once this command ends).')

    def test_legion_folder_is_recognised_by_any_marker_file(self):
        for n, name in enumerate(('app/VERSION', 'profile.json', 'security.json', 'installed.json')):
            with self.subTest(name=name):
                folder = self.tmp / f'marked{n}'
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text('0.3.0\n', encoding='utf-8')
                self.assertTrue(local._is_legion_home(folder))

    def test_home_folder_itself_is_never_legion(self):
        (self.home / 'profile.json').write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_legion_home(self.home))

    def test_folder_above_home_is_never_legion(self):
        (self.tmp / 'profile.json').write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_legion_home(self.tmp))

    def test_drive_root_is_never_legion(self):
        self.assertFalse(local._is_legion_home(Path(self.tmp.anchor)))

    def test_folder_with_a_git_entry_is_never_legion(self):
        self.make_legion('profile.json', '.git/HEAD')
        self.assertFalse(local._is_legion_home(self.legion))

    def test_folder_without_legion_marker_files_is_never_legion(self):
        self.legion.mkdir()
        (self.legion / 'notes.txt').write_text('mine\n', encoding='utf-8')
        self.assertFalse(local._is_legion_home(self.legion))

    def test_plugin_only_folder_needs_both_applied_and_projects(self):
        for n, files in enumerate((('applied.json', 'projects.json'), ('applied.json',), ('projects.json',))):
            with self.subTest(files=files):
                folder = self.tmp / f'plugin{n}'
                folder.mkdir()
                for name in files: (folder / name).write_text('{}', encoding='utf-8')
                self.assertIs(local._is_legion_home(folder), len(files) == 2)
        (self.home / 'applied.json').write_text('{}', encoding='utf-8')
        (self.home / 'projects.json').write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_legion_home(self.home))

    def test_plugin_only_folder_with_a_git_entry_is_never_legion(self):
        self.legion.mkdir()
        for name in ('applied.json', 'projects.json', '.git/HEAD'):
            (self.legion / name).parent.mkdir(parents=True, exist_ok=True)
            (self.legion / name).write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_legion_home(self.legion))

    def test_legion_names_accepts_leftovers_and_rejects_foreign_entries(self):
        for name in ('applied.json.k3j2h1.tmp', '.DS_Store', 'projects.json', 'memory.jsonl.lock'):
            with self.subTest(name=name):
                self.assertTrue(local.LEGION_NAMES.fullmatch(name))
        for name in ('applied.json.bak', 'notes.txt', 'applied.json.tmp.bak'):
            with self.subTest(name=name):
                self.assertIsNone(local.LEGION_NAMES.fullmatch(name))

    def test_plugin_only_folder_with_a_leftover_or_ds_store_is_legion(self):
        self.legion.mkdir()
        for name in ('applied.json', 'projects.json', 'applied.json.k3j2h1.tmp', '.DS_Store'):
            (self.legion / name).write_text('{}', encoding='utf-8')
        self.assertTrue(local._is_legion_home(self.legion))
        (self.legion / 'applied.json.bak').write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_legion_home(self.legion))

    def add_shim(self):
        self.bin.mkdir(parents=True, exist_ok=True)
        (self.bin / 'legion').write_text(f'# {SCRIPT_MARK}\n', encoding='utf-8')

    def home_part_lines(self, folder):
        self.add_shim()
        env = {**self.env, 'LEGION_HOME': str(folder)}
        part = local.home_part(env, {'settings_failed': False})
        return part.remove()

    def test_legion_folder_and_shim_are_removed(self):
        self.make_legion()
        self.add_shim()
        lines = self.home_part_lines(self.legion)
        self.assertFalse(self.legion.exists())
        self.assertFalse((self.bin / 'legion').exists())
        self.assertIn(f"Removed: Legion's folder ({self.legion}).", lines)

    def test_folders_that_are_not_legion_are_kept_and_reported(self):
        cases = {
            'home folder itself': (self.home, ['profile.json']),
            'folder above home': (self.tmp, ['profile.json']),
            'notes folder': (self.tmp / 'notes', ['notes.txt']),
            'profile with git': (self.tmp / 'repo', ['profile.json', '.git/HEAD']),
        }
        for label, (folder, files) in cases.items():
            with self.subTest(label):
                folder.mkdir(parents=True, exist_ok=True)
                for name in files:
                    (folder / name).parent.mkdir(parents=True, exist_ok=True)
                    (folder / name).write_text('x\n', encoding='utf-8')
                lines = self.home_part_lines(folder)
                self.assertTrue(folder.is_dir())
                self.assertTrue(all((folder / n).exists() for n in files))
                self.assertIn(f"Left: {folder} (Legion cannot tell that everything in it is Legion's, so it was not deleted).", lines)

    def test_settings_failure_keeps_folder_and_shims(self):
        self.make_legion()
        self.add_shim()
        part = local.home_part(self.env, {'settings_failed': True})
        lines = part.remove()
        self.assertTrue(self.legion.is_dir() and (self.bin / 'legion').exists())
        self.assertEqual(lines, [f'Left: {self.legion} (your Claude settings could not be changed, so it is kept).'])

    def test_folder_that_will_not_delete_is_reported(self):
        self.make_legion()
        with mock.patch.object(local.shutil, 'rmtree', side_effect=OSError('in use')):
            lines = self.home_part_lines(self.legion)
        self.assertIn(f'Could not remove {self.legion}: close Claude Code and delete it by hand.', lines)


if __name__ == '__main__':
    unittest.main()
