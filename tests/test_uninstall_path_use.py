"""solis uninstall: which folders on the Windows Path stay in use, and what the Left lines say."""
import random, sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import FakeWinreg, Sandbox  # noqa: E402
from installer import uninstall_local as local  # noqa: E402

LATER = "To remove one later, edit Path in Windows's Environment Variables."


def put(folder, *names):
    """A folder holding files with these names (empty when none are named)."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in names: (folder / name).write_text('x\n', encoding='utf-8')
    return folder


class FolderUse(Sandbox):
    def test_usage_claude_by_name_in_any_case_is_in_use(self):
        self.assertEqual(local._usage(put(self.tmp / 'bin', 'CLAUDE.exe'), False, False), (True, ['claude']))

    def test_usage_empty_or_missing_folder_is_not_in_use(self):
        self.assertEqual(local._usage(put(self.tmp / 'empty'), False, False), (False, []))
        self.assertEqual(local._usage(self.tmp / 'missing', False, False), (False, []))

    def test_usage_launchers_are_in_use_while_they_stay(self):
        self.assertEqual(local._usage(put(self.tmp / 'launch', 'solis.cmd', 'LEGION.exe'), False, False), (True, ['solis', 'legion']))

    def test_usage_launchers_do_not_count_once_this_run_removed_them(self):
        self.assertEqual(local._usage(put(self.tmp / 'launch', 'solis.cmd', 'LEGION.exe'), False, True), (False, []))

    def test_usage_claude_next_to_removed_launchers_is_still_in_use(self):
        self.assertEqual(local._usage(put(self.tmp / 'bin', 'claude.exe', 'solis.cmd'), False, True), (True, ['claude']))

    def test_usage_folder_with_only_subfolders_is_not_in_use(self):
        (self.tmp / 'dirs' / 'claude').mkdir(parents=True)
        self.assertEqual(local._usage(self.tmp / 'dirs', False, False), (False, []))

    def test_usage_unreadable_folder_is_not_in_use(self):
        with mock.patch.object(Path, 'iterdir', side_effect=OSError('denied')):
            self.assertEqual(local._usage(self.tmp, False, False), (False, []))

    def test_usage_other_program_alone_is_in_use_without_a_tool_name(self):
        self.assertEqual(local._usage(put(self.tmp / 'uv', 'uv.exe'), False, False), (True, []))

    def test_usage_ignores_claude_leftovers_and_mac_metadata(self):
        self.assertEqual(local._usage(put(self.tmp / 'bin', 'claude.exe.old.123', '.DS_Store'), False, False), (False, []))

    def test_usage_mise_shims_are_gone_whatever_they_hold_once_mise_is_removed(self):
        shims = put(self.tmp / 'mise' / 'shims', 'node', 'ruff.exe', 'claude.exe')
        self.assertEqual(local._usage(shims, True, False), (False, []))

    def test_usage_mise_shims_match_in_any_case(self):
        shims = put(self.tmp / 'MISE' / 'Shims', 'node')
        self.assertEqual(local._usage(shims, True, False), (False, []))

    def test_usage_mise_shims_are_judged_by_their_files_while_mise_stays(self):
        self.assertEqual(local._usage(put(self.tmp / 'mise' / 'shims', 'node', 'ruff.exe'), False, False), (True, ['node']))

    def test_usage_folder_named_shims_elsewhere_is_judged_by_its_files(self):
        self.assertEqual(local._usage(put(self.tmp / 'other' / 'shims', 'node'), True, False), (True, ['node']))

    def test_tail_names_the_tools_that_keep_a_folder_in_use(self):
        cases = {(): 'because other programs in it are still used.',
                 ('solis',): 'so solis keeps working.',
                 ('claude', 'solis'): 'so claude and solis keep working.',
                 ('node', 'python'): 'so node and python keep working.',
                 ('claude', 'node', 'python'): 'so claude, node and python keep working.'}
        for names, want in cases.items():
            with self.subTest(names=names):
                self.assertEqual(local._tail(list(names)), want)

    def test_tail_reason_names_the_folders_it_is_given(self):
        self.assertEqual(local._tail([], 'the folders they add'), 'because other programs in the folders they add are still used.')


class WindowsPath(Sandbox):
    def run_user_path(self, value, entries, mise_gone=False, commands_gone=False):
        fake = FakeWinreg(value)
        with mock.patch.dict(sys.modules, {'winreg': fake}):
            lines = local._user_path(entries, mise_gone, commands_gone)
        return lines, fake.writes

    def test_folder_with_claude_stays_and_nothing_is_written(self):
        bin_dir = str(put(self.tmp / 'local-bin', 'claude.exe'))
        lines, writes = self.run_user_path(f'C:\\Tools;{bin_dir}', [bin_dir])
        self.assertEqual((lines, writes), ([f'Left on your Windows Path: {bin_dir}, so claude keeps working.', LATER], []))

    def test_empty_folder_is_removed(self):
        empty = str(put(self.tmp / 'empty'))
        lines, writes = self.run_user_path(f'C:\\Tools;{empty}', [empty])
        self.assertEqual((lines, writes), (['Removed: 1 folder(s) from your Windows Path.'], ['C:\\Tools']))

    def test_launcher_folder_stays_while_the_command_stays(self):
        launch = str(put(self.tmp / 'launch', 'solis.cmd', 'legion.cmd'))
        lines, writes = self.run_user_path(launch, [launch])
        self.assertEqual((lines, writes), ([f'Left on your Windows Path: {launch}, so solis and legion keep working.', LATER], []))

    def test_launcher_folder_goes_once_this_run_removed_the_command(self):
        launch = str(put(self.tmp / 'launch', 'solis.cmd'))
        lines, writes = self.run_user_path(f'C:\\Tools;{launch}', [launch], commands_gone=True)
        self.assertEqual((lines, writes), (['Removed: 1 folder(s) from your Windows Path.'], ['C:\\Tools']))

    def test_missing_folder_is_removed(self):
        gone = str(self.tmp / 'gone')
        lines, writes = self.run_user_path(f'C:\\Tools;{gone}', [gone])
        self.assertEqual((lines, writes), (['Removed: 1 folder(s) from your Windows Path.'], ['C:\\Tools']))

    def test_other_program_alone_stays_with_the_reason(self):
        uv = str(put(self.tmp / 'uv', 'uv.exe'))
        lines, writes = self.run_user_path(uv, [uv])
        self.assertEqual((lines, writes), ([f'Left on your Windows Path: {uv}, because other programs in it are still used.', LATER], []))

    def test_one_kept_and_one_removed_in_one_run(self):
        bin_dir, empty = str(put(self.tmp / 'local-bin', 'claude.exe')), str(put(self.tmp / 'empty'))
        lines, writes = self.run_user_path(f'{empty};{bin_dir}', [empty, bin_dir])
        self.assertEqual(lines, ['Removed: 1 folder(s) from your Windows Path.',
                                 f'Left on your Windows Path: {bin_dir}, so claude keeps working.', LATER])
        self.assertEqual(writes, [bin_dir])

    def test_other_entries_keep_their_exact_text(self):
        bin_dir, empty = str(put(self.tmp / 'local-bin', 'claude.exe')), str(put(self.tmp / 'empty'))
        _, writes = self.run_user_path(f'C:\\Tools  ;{empty};%USERPROFILE%\\Foo;{bin_dir};', [empty, bin_dir])
        self.assertEqual(writes, [f'C:\\Tools  ;%USERPROFILE%\\Foo;{bin_dir};'])

    def test_registry_write_failure_is_reported(self):
        empty = str(put(self.tmp / 'empty'))
        fake = FakeWinreg(f'C:\\Tools;{empty}')
        fake.SetValueEx = mock.Mock(side_effect=OSError('denied'))
        with mock.patch.dict(sys.modules, {'winreg': fake}):
            lines = local._user_path([empty])
        self.assertEqual(lines, ['Could not: change your Windows Path (denied). Remove the Solis folders from it by hand.'])

    def test_mise_shims_go_whatever_they_hold_once_mise_is_removed(self):
        shims = str(put(self.tmp / 'mise' / 'shims', 'node', 'ruff.exe'))
        lines, writes = self.run_user_path(shims, [shims], mise_gone=True)
        self.assertEqual((lines, writes), (['Removed: 1 folder(s) from your Windows Path.'], ['']))

    def test_mise_shims_stay_with_node_and_python_while_mise_stays(self):
        shims = str(put(self.tmp / 'mise' / 'shims', 'node', 'python'))
        lines, writes = self.run_user_path(shims, [shims])
        self.assertEqual((lines, writes), ([f'Left on your Windows Path: {shims}, so node and python keep working.', LATER], []))

    def test_random_registry_keeps_exactly_the_folders_in_use(self):
        # seeded, stdlib only (no PBT dependency): the oracle is the kind each folder was built as
        rng = random.Random(20261230)
        for trial in range(40):
            base, in_use, solis = self.tmp / f't{trial}', {}, []
            for i in range(rng.randint(1, 6)):
                kind = rng.choice(['claude', 'uv', 'empty', 'missing', 'launcher'])
                folder = base / f'{kind}{i}'
                names = {'claude': ['claude.exe'], 'uv': ['uv.exe'], 'launcher': ['solis.cmd']}.get(kind, [])
                if kind != 'missing': put(folder, *names)
                in_use[str(folder)] = kind in ('claude', 'uv', 'launcher')
                solis.append(str(folder))
            others = [f'C:\\Other{i}' for i in range(rng.randint(0, 3))]
            parts = solis + others
            rng.shuffle(parts)
            value = ';'.join(parts)
            fake = FakeWinreg(value)
            with mock.patch.dict(sys.modules, {'winreg': fake}):
                local._user_path(solis)
            want = ';'.join(p for p in parts if p in others or in_use.get(p))
            self.assertEqual(fake.writes[-1] if fake.writes else value, want, value)


if __name__ == '__main__':
    unittest.main()
