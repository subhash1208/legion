"""solis uninstall, end to end: which Path folders stay when mise, the solis command or Ctrl+C change what is still in use."""
import io, os, sys, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import FakeWinreg, Sandbox, Tty  # noqa: E402
from fake_claude import FakeClaude  # noqa: E402
from installer import floor, uninstall as walk, uninstall_local as local  # noqa: E402
from installer.command import SCRIPT_MARKS  # noqa: E402

PROFILE = '# solis: mise shims\nexport PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"\n# solis: end mise shims\n'
REMOVED_BLOCK = 'Removed: the Solis block from {}.'
LATER = "To remove one later, edit Path in Windows's Environment Variables."


def kept(prof, why):
    return f'Left: the Solis lines in {prof}, {why} To remove them later, delete the lines from "# solis: mise shims" to "# solis: end mise shims".'


class PathFlow(Sandbox):
    def setUp(self):
        super().setUp()
        self.shims = self.home / '.local' / 'share' / 'mise' / 'shims'
        self.local_bin = self.home / '.local' / 'bin'
        self.winreg = FakeWinreg(f'C:\\Tools;{self.shims};{self.local_bin}')
        self.prof = None

    def set_path_record(self, tools):
        """The Path part for this platform: the two folders in the user Path on Windows, the shell block elsewhere."""
        if os.name == 'nt':
            self.record(tools={**tools, 'user_path': [str(self.shims), str(self.local_bin)]})
            return
        self.prof = self.home / '.profile'
        self.prof.write_text(PROFILE, encoding='utf-8')
        self.record(tools={**tools, 'profile': str(self.prof)})

    def walk(self, answers, all_=True, env=None, code=0):
        with mock.patch.dict(sys.modules, {'winreg': self.winreg}), mock.patch.object(local.subprocess, 'Popen'):
            return self.uninstall_run(FakeClaude(), all_=all_, answers=answers, env=env, code=code)

    def interrupted(self, tools):
        """Runs the walk with Ctrl+C on the first tool command; returns what was printed."""
        self.set_path_record(tools)
        out = io.StringIO()

        def call(argv): raise KeyboardInterrupt

        with mock.patch.dict(sys.modules, {'winreg': self.winreg}), redirect_stdout(out):
            with self.assertRaises(KeyboardInterrupt):
                walk.uninstall(self.env, Tty(), all_=True, dry_run=False, run=FakeClaude(), ask=lambda q: 'remove',
                               confirm=lambda q: True, call=call)
        return out.getvalue()

    def assert_shims_kept_for_node(self, out):
        if os.name == 'nt':
            self.assertIn(f'Left on your Windows Path: {self.shims}, so node keeps working.', out)
            self.assertIn(LATER, out)
        else:
            self.assertIn(kept(self.prof, 'so node keeps working.'), out)
            self.assertEqual(self.prof.read_text(encoding='utf-8'), PROFILE)

    def test_failed_mise_removal_keeps_shims_with_node(self):
        put(self.shims, 'node')
        self.set_path_record({'mise': 'brew', 'mise_tools': True})
        r = self.walk(['remove'], code=1)
        self.assertIn('Could not: remove mise.', r.out)
        self.assert_shims_kept_for_node(r.out)

    def test_removed_mise_takes_its_shims_whatever_they_hold(self):
        put(self.shims, 'node', 'ruff.exe')
        self.set_path_record({'mise': 'brew', 'mise_tools': True})
        r = self.walk(['remove'])
        self.assertIn(['brew', 'uninstall', 'mise'], r.calls)
        if os.name == 'nt': self.assertIn('Removed: 2 folder(s) from your Windows Path.', r.out)
        else: self.assertIn(REMOVED_BLOCK.format(self.prof), r.out)

    def test_only_node_and_python_recorded_leaves_the_files_to_decide(self):
        put(self.shims, 'node')
        self.set_path_record({'mise_tools': True})
        r = self.walk(['remove'])
        self.assertEqual(r.calls, [['mise', 'unuse', '-g', 'node@26', 'python@3.14']])
        self.assert_shims_kept_for_node(r.out)

    def test_unknown_mise_install_method_keeps_shims_with_node(self):
        put(self.shims, 'node')
        self.set_path_record({'mise': 'snap'})
        r = self.walk(['remove'])
        self.assertEqual(r.calls, [])
        self.assertIn('Remove mise by hand: Solis does not know how it was installed.', r.out)
        self.assert_shims_kept_for_node(r.out)

    def test_ctrl_c_during_the_tools_still_runs_the_path_part(self):
        put(self.shims, 'node')
        out = self.interrupted({'mise_tools': True, 'mise': 'brew'})
        self.assert_shims_kept_for_node(out)

    def test_launchers_removed_this_run_let_their_folder_go(self):
        self.make_solis()
        name = 'solis.cmd' if os.name == 'nt' else 'solis'
        put(self.local_bin)
        (self.local_bin / name).write_text(f'# {SCRIPT_MARKS[0]}\n', encoding='utf-8')
        self.set_path_record({})
        r = self.walk([], env={**self.env, 'SOLIS_BIN': str(self.local_bin)})
        self.assertIn(f'Removed: {self.local_bin / name}', r.out)
        if os.name == 'nt':
            self.assertIn('Removed: 2 folder(s) from your Windows Path.', r.out)
            self.assertEqual(self.winreg.writes, ['C:\\Tools'])
        else:
            self.assertIn(REMOVED_BLOCK.format(self.prof), r.out)

    def test_the_persons_own_solis_file_keeps_its_folder(self):
        self.make_solis()
        put(self.local_bin, 'solis')  # no Solis mark in it, so it is not Solis's command
        self.set_path_record({})
        r = self.walk([], env={**self.env, 'SOLIS_BIN': str(self.local_bin)})
        self.assertIn("Removed: Solis's folder", r.out)
        self.assertTrue((self.local_bin / 'solis').exists())
        if os.name == 'nt':
            self.assertIn(f'Left on your Windows Path: {self.local_bin}, so solis keeps working.', r.out)
        else:
            self.assertIn(kept(self.prof, 'so solis keeps working.'), r.out)

    def test_launchers_stay_when_the_home_part_is_not_chosen(self):
        self.make_solis()
        name = 'solis.cmd' if os.name == 'nt' else 'solis'
        put(self.local_bin)
        (self.local_bin / name).write_text(f'# {SCRIPT_MARKS[0]}\n', encoding='utf-8')
        self.set_path_record({})
        r = self.walk(['y', 'n'], all_=False, env={**self.env, 'SOLIS_BIN': str(self.local_bin)})
        self.assertTrue((self.local_bin / name).exists())
        if os.name == 'nt':
            self.assertIn(f'Left on your Windows Path: {self.local_bin}, so solis keeps working.', r.out)
            self.assertIn(LATER, r.out)
            self.assertEqual(self.winreg.writes, [f'C:\\Tools;{self.local_bin}'])
        else:
            self.assertIn(kept(self.prof, 'so solis keeps working.'), r.out)

    def test_launchers_stay_when_only_other_parts_were_removed(self):
        self.make_solis()
        self.write_settings({'permissions': {'deny': floor.floor_rules()}})
        self.record(floor_rules=floor.floor_rules())
        name = 'solis.cmd' if os.name == 'nt' else 'solis'
        put(self.local_bin)
        (self.local_bin / name).write_text(f'# {SCRIPT_MARKS[0]}\n', encoding='utf-8')
        self.set_path_record({})
        r = self.walk(['y', 'y', 'n'], all_=False, env={**self.env, 'SOLIS_BIN': str(self.local_bin)})
        self.assertIn("Removed: Solis's changes to your Claude settings", r.out)
        self.assertTrue((self.local_bin / name).exists())
        if os.name == 'nt':
            self.assertIn(f'Left on your Windows Path: {self.local_bin}, so solis keeps working.', r.out)
        else:
            self.assertIn(kept(self.prof, 'so solis keeps working.'), r.out)

    def test_launcher_that_could_not_be_deleted_keeps_its_folder(self):
        self.make_solis()
        name = 'solis.cmd' if os.name == 'nt' else 'solis'
        put(self.local_bin)
        shim = self.local_bin / name
        shim.write_text(f'# {SCRIPT_MARKS[0]}\n', encoding='utf-8')
        self.set_path_record({})
        env = {**self.env, 'SOLIS_BIN': str(self.local_bin)}
        with mock.patch.object(local.subprocess, 'Popen', side_effect=OSError('locked')), \
                mock.patch.object(local.Path, 'unlink', side_effect=OSError('locked')):
            r = self.uninstall_run_patched(env)
        self.assertIn(f'Could not: remove {shim} (delete it by hand).', r.out)
        self.assertTrue(shim.exists())
        if os.name == 'nt':
            self.assertIn(f'Left on your Windows Path: {self.local_bin}, so solis keeps working.', r.out)
        else:
            self.assertIn(kept(self.prof, 'so solis keeps working.'), r.out)

    def uninstall_run_patched(self, env):
        with mock.patch.dict(sys.modules, {'winreg': self.winreg}):
            return self.uninstall_run(FakeClaude(), all_=True, env=env)

    def test_launchers_stay_when_the_settings_could_not_change(self):
        self.make_solis()
        self.record(floor_rules=floor.floor_rules())
        self.write_settings('{not json')
        name = 'solis.cmd' if os.name == 'nt' else 'solis'
        put(self.local_bin)
        (self.local_bin / name).write_text(f'# {SCRIPT_MARKS[0]}\n', encoding='utf-8')
        self.set_path_record({})
        r = self.walk([], env={**self.env, 'SOLIS_BIN': str(self.local_bin)})
        self.assertIn('your Claude settings could not be changed, so it is kept', r.out)
        self.assertTrue((self.local_bin / name).exists())
        if os.name == 'nt':
            self.assertIn(f'Left on your Windows Path: {self.local_bin}, so solis keeps working.', r.out)
        else:
            self.assertIn(kept(self.prof, 'so solis keeps working.'), r.out)


def put(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names: (folder / name).write_text('x\n', encoding='utf-8')
    return folder


if __name__ == '__main__':
    unittest.main()
