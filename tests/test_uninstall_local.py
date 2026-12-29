"""solis uninstall, this machine's parts: the Windows Path, the shell profile, the command files, and Solis's folder."""
import os, random, subprocess, sys, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import FakeWinreg, Sandbox  # noqa: E402
from installer import uninstall_local as local  # noqa: E402
from installer.command import SCRIPT_MARKS  # noqa: E402

BLOCK = f'# solis: mise shims\nexport PATH="$HOME/.local/share/mise/shims:$PATH"\n# solis: end mise shims\n'
MY_FOLDER = r'D:\Home\me\.local\bin'


class LocalParts(Sandbox):
    def test_strip_block_keeps_the_users_own_lines(self):
        text = f'alias ll=ls\n{BLOCK}export EDITOR=vi\n'
        self.assertEqual(local._strip_block(text), 'alias ll=ls\nexport EDITOR=vi\n')

    def test_strip_block_removes_exactly_the_block_for_any_surrounding_lines(self):
        # property: stripping the block returns the surrounding lines unchanged (seeded, stdlib only: no PBT dependency)
        rng = random.Random(20261221)
        words = ['alias x=1', '', 'export A=b', '  # note', 'echo "solis"', 'PATH=$PATH:/x']
        for _ in range(300):
            pre, body, post = ([rng.choice(words) for _ in range(rng.randint(0, 5))] for _ in range(3))
            mark, end = rng.choice(local.MARKS)  # both the new and the 0.8 block
            text = ''.join(f'{line}\n' for line in pre) + f'{mark}\n' + ''.join(f'{line}\n' for line in body)
            text += f'{end}\n' + ''.join(f'{line}\n' for line in post)
            self.assertEqual(local._strip_block(text), ''.join(f'{line}\n' for line in [*pre, *post]), text)

    def test_strip_block_without_a_block_or_with_reversed_markers_is_none(self):
        self.assertIsNone(local._strip_block('alias ll=ls\n'))
        for mark, end in local.MARKS:
            with self.subTest(mark=mark):
                self.assertIsNone(local._strip_block(f'{end}\n{mark}\n'))

    def test_profile_block_is_removed(self):
        prof = self.tmp / '.profile'
        prof.write_text(f'alias ll=ls\n{BLOCK}', encoding='utf-8')
        lines = local._profile(prof)
        self.assertEqual(prof.read_text(encoding='utf-8'), 'alias ll=ls\n')
        self.assertEqual(lines, [f'Removed: the Solis block from {prof}.'])

    def test_profile_without_block_is_left(self):
        prof = self.tmp / '.profile'
        prof.write_text('alias ll=ls\n', encoding='utf-8')
        self.assertEqual(local._profile(prof), [f"Left: {prof} (Solis's block is not in it any more)."])

    def test_profile_unreadable_is_reported(self):
        prof = self.tmp / 'profile-dir'
        prof.mkdir()
        self.assertTrue(local._profile(prof)[0].startswith('Could not: remove the Solis block from'))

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
        self.assertEqual((part.key, part.label), ('path', 'The folders Solis added to your Windows Path (kept while Claude Code, Node, Python or other programs still use them)'))
        self.assertIsNone(local.path_part({'tools': {'profile': str(self.tmp / '.profile')}}))

    @unittest.skipUnless(os.name != 'nt', 'the user Path is only edited on Windows')
    def test_user_path_entries_are_ignored_off_windows(self):
        self.assertIsNone(local.path_part({'tools': {'user_path': [MY_FOLDER]}}))

    def test_user_path_drops_only_solis_folders(self):
        folder = self.tmp / 'solis-bin'  # empty: not in use, so Solis's entry goes
        fake = FakeWinreg(rf'C:\Tools;{folder};D:\x')
        with mock.patch.dict(sys.modules, {'winreg': fake}):
            lines = local._user_path([str(folder)])
        self.assertEqual(lines, ['Removed: 1 folder(s) from your Windows Path.'])
        self.assertEqual(fake.writes, [r'C:\Tools;D:\x'])

    def test_user_path_without_solis_folders_is_left_alone(self):
        fake = FakeWinreg(r'C:\Tools;D:\x')
        with mock.patch.dict(sys.modules, {'winreg': fake}):
            lines = local._user_path([MY_FOLDER])
        self.assertEqual((lines, fake.writes), (['Left: your Windows Path (the Solis folders are not in it).'], []))

    def test_user_path_registry_error_is_reported(self):
        with mock.patch.dict(sys.modules, {'winreg': FakeWinreg('x', fail=True)}):
            lines = local._user_path([MY_FOLDER])
        self.assertEqual(lines, ['Could not: change your Windows Path (registry locked). '
                                 'Remove the Solis folders from it by hand.'])

    def test_script_file_is_deleted(self):
        script = self.bin / 'solis'
        self.bin.mkdir()
        script.write_text(f'# {SCRIPT_MARKS[0]}\n', encoding='utf-8')
        self.assertEqual(local._delete_script(script), f'Removed: {script}.')
        self.assertFalse(script.exists())

    @unittest.skipUnless(os.name != 'nt', 'solis.cmd is only written on Windows')
    def test_cmd_shim_is_deleted_directly_off_windows(self):
        self.bin.mkdir()
        script = self.bin / 'solis.cmd'
        script.write_text(f'@echo off\r\nrem {SCRIPT_MARKS[0]}\r\n', encoding='utf-8')
        self.assertEqual(local._delete_script(script), f'Removed: {script}.')
        self.assertFalse(script.exists())

    @unittest.skipUnless(os.name == 'nt', 'the batch file is deleted after it exits, only on Windows')
    def test_cmd_shim_is_deleted_by_a_detached_process_on_windows(self):
        self.bin.mkdir()
        script = self.bin / 'solis.cmd'
        script.write_text(f'@echo off\r\nrem {SCRIPT_MARKS[0]}\r\n', encoding='utf-8')
        with mock.patch.object(local.subprocess, 'Popen') as popen:
            line = local._delete_script(script)
        self.assertTrue(script.exists())  # not deleted while this process still runs
        self.assertEqual(popen.call_args.args[0], f'cmd /c set /p x=& ping -n 3 127.0.0.1 >nul & del /f /q "{script}"')
        self.assertEqual(popen.call_args.kwargs['creationflags'], local.DETACHED | local.NEW_GROUP)
        self.assertEqual(line, f'Removed: {script} (it goes once this command ends).')

    @unittest.skipUnless(os.name == 'nt', 'the batch file is deleted after it exits, only on Windows')
    def test_cmd_shim_stays_until_a_slow_uninstall_ends_then_goes(self):
        # deleting it sooner made cmd end a slow uninstall with "The batch file cannot be found."
        self.bin.mkdir()
        script = self.bin / 'solis.cmd'
        script.write_text('@echo off\r\n', encoding='utf-8')
        code = ('import sys, time; from pathlib import Path; from installer import uninstall_local as local; '
                'p = Path(sys.argv[1]); local._delete_script(p); time.sleep(5); print(p.exists())')
        r = subprocess.run([sys.executable, '-c', code, str(script)], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), 'True', r.stderr)
        end = time.monotonic() + 30
        while script.exists() and time.monotonic() < end: time.sleep(0.5)
        self.assertFalse(script.exists())

    def test_solis_folder_is_recognised_by_any_marker_file(self):
        for n, name in enumerate(('app/VERSION', 'profile.json', 'security.json', 'installed.json')):
            with self.subTest(name=name):
                folder = self.tmp / f'marked{n}'
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text('0.3.0\n', encoding='utf-8')
                self.assertTrue(local._is_solis_home(folder))

    def test_home_folder_itself_is_never_solis(self):
        (self.home / 'profile.json').write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_solis_home(self.home))

    def test_folder_above_home_is_never_solis(self):
        (self.tmp / 'profile.json').write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_solis_home(self.tmp))

    def test_drive_root_is_never_solis(self):
        self.assertFalse(local._is_solis_home(Path(self.tmp.anchor)))

    def test_folder_with_a_git_entry_is_never_solis(self):
        self.make_solis('profile.json', '.git/HEAD')
        self.assertFalse(local._is_solis_home(self.solis))

    def test_folder_without_solis_marker_files_is_never_solis(self):
        self.solis.mkdir()
        (self.solis / 'notes.txt').write_text('mine\n', encoding='utf-8')
        self.assertFalse(local._is_solis_home(self.solis))

    def test_plugin_only_folder_needs_both_applied_and_projects(self):
        for n, files in enumerate((('applied.json', 'projects.json'), ('applied.json',), ('projects.json',))):
            with self.subTest(files=files):
                folder = self.tmp / f'plugin{n}'
                folder.mkdir()
                for name in files: (folder / name).write_text('{}', encoding='utf-8')
                self.assertIs(local._is_solis_home(folder), len(files) == 2)
        (self.home / 'applied.json').write_text('{}', encoding='utf-8')
        (self.home / 'projects.json').write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_solis_home(self.home))

    def test_plugin_only_folder_with_a_git_entry_is_never_solis(self):
        self.solis.mkdir()
        for name in ('applied.json', 'projects.json', '.git/HEAD'):
            (self.solis / name).parent.mkdir(parents=True, exist_ok=True)
            (self.solis / name).write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_solis_home(self.solis))

    def test_solis_names_accepts_leftovers_and_rejects_foreign_entries(self):
        for name in ('applied.json.k3j2h1.tmp', '.DS_Store', 'projects.json', 'memory.jsonl.lock'):
            with self.subTest(name=name):
                self.assertTrue(local.SOLIS_NAMES.fullmatch(name))
        for name in ('applied.json.bak', 'notes.txt', 'applied.json.tmp.bak'):
            with self.subTest(name=name):
                self.assertIsNone(local.SOLIS_NAMES.fullmatch(name))

    def test_plugin_only_folder_with_a_leftover_or_ds_store_is_solis(self):
        self.solis.mkdir()
        for name in ('applied.json', 'projects.json', 'applied.json.k3j2h1.tmp', '.DS_Store'):
            (self.solis / name).write_text('{}', encoding='utf-8')
        self.assertTrue(local._is_solis_home(self.solis))
        (self.solis / 'applied.json.bak').write_text('{}', encoding='utf-8')
        self.assertFalse(local._is_solis_home(self.solis))

    def add_shim(self):
        self.bin.mkdir(parents=True, exist_ok=True)
        (self.bin / 'solis').write_text(f'# {SCRIPT_MARKS[0]}\n', encoding='utf-8')

    def home_part_lines(self, folder):
        self.add_shim()
        env = {**self.env, 'SOLIS_HOME': str(folder)}
        part = local.home_part(env, {'settings_failed': False})
        return part.remove()

    def test_solis_folder_and_shim_are_removed(self):
        self.make_solis()
        self.add_shim()
        lines = self.home_part_lines(self.solis)
        self.assertFalse(self.solis.exists())
        self.assertFalse((self.bin / 'solis').exists())
        self.assertIn(f"Removed: Solis's folder ({self.solis}).", lines)

    def test_folders_that_are_not_solis_are_kept_and_reported(self):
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
                self.assertIn(f"Left: {folder} (Solis cannot tell that everything in it is Solis's, so it was not deleted).", lines)

    def test_settings_failure_keeps_folder_and_shims(self):
        self.make_solis()
        self.add_shim()
        part = local.home_part(self.env, {'settings_failed': True})
        lines = part.remove()
        self.assertTrue(self.solis.is_dir() and (self.bin / 'solis').exists())
        self.assertEqual(lines, [f'Left: {self.solis} (your Claude settings could not be changed, so it is kept).'])

    def test_folder_that_will_not_delete_is_reported(self):
        self.make_solis()
        with mock.patch.object(local.shutil, 'rmtree', side_effect=OSError('in use')):
            lines = self.home_part_lines(self.solis)
        self.assertIn(f'Could not remove {self.solis}: close Claude Code and delete it by hand.', lines)


if __name__ == '__main__':
    unittest.main()
