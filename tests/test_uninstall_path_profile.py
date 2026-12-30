"""solis uninstall: the shell profile block stays while Claude Code, Node, Python, the solis command or other programs use its folders."""
import os, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from uninstall_support import Sandbox  # noqa: E402
from installer import uninstall_local as local  # noqa: E402

PROFILE = '# solis: mise shims\nexport PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"\n# solis: end mise shims\n'
LEGACY = PROFILE.replace('# solis:', '# legion:')


def brew_block(brew):
    """The block a run writes when Homebrew's git folder leads the PATH."""
    return f'# solis: mise shims\nexport PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:{brew.as_posix()}:$PATH"\n# solis: end mise shims\n'
REMOVED_BLOCK = 'Removed: the Solis block from {}.'
FOLDERS = 'because other programs in the folders they add are still used.'


def kept(prof, why, mark='# solis: mise shims', end='# solis: end mise shims'):
    return f'Left: the Solis lines in {prof}, {why} To remove them later, delete the lines from "{mark}" to "{end}".'


def put(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names: (folder / name).write_text('x\n', encoding='utf-8')
    return folder


class ShellProfile(Sandbox):
    def profile(self, text=PROFILE):
        prof = self.tmp / '.profile'
        prof.write_text(text, encoding='utf-8')
        return prof

    def shims(self, *names): return put(self.home / '.local' / 'share' / 'mise' / 'shims', *names)

    def local_bin(self, *names): return put(self.home / '.local' / 'bin', *names)

    def test_block_kept_while_shims_hold_node(self):
        self.shims('node')
        prof = self.profile()
        self.assertEqual(local._profile(prof), [kept(prof, 'so node keeps working.')])
        self.assertEqual(prof.read_text(encoding='utf-8'), PROFILE)

    def test_block_kept_names_every_tool_in_either_folder(self):
        self.shims('node')
        self.local_bin('claude', 'python')
        prof = self.profile()
        self.assertEqual(local._profile(prof), [kept(prof, 'so claude, node and python keep working.')])

    def test_block_kept_with_another_program_says_why(self):
        self.local_bin('uv')
        prof = self.profile()
        self.assertEqual(local._profile(prof), [kept(prof, FOLDERS)])

    def test_block_kept_while_the_solis_command_stays(self):
        self.local_bin('solis')
        prof = self.profile()
        self.assertEqual(local._profile(prof), [kept(prof, 'so solis keeps working.')])
        self.assertEqual(prof.read_text(encoding='utf-8'), PROFILE)

    def test_block_removed_once_this_run_removed_the_solis_command(self):
        self.local_bin('solis')
        prof = self.profile(f'alias ll=ls\n{PROFILE}')
        self.assertEqual(local._profile(prof, False, True), [REMOVED_BLOCK.format(prof)])
        self.assertEqual(prof.read_text(encoding='utf-8'), 'alias ll=ls\n')

    def test_block_removed_when_folders_hold_nothing_or_only_leftovers(self):
        self.local_bin('claude.exe.old.123', '.DS_Store')
        prof = self.profile()
        self.assertEqual(local._profile(prof), [REMOVED_BLOCK.format(prof)])
        self.assertEqual(prof.read_text(encoding='utf-8'), '')

    def test_mise_shims_go_with_the_block_whatever_they_hold_once_mise_is_removed(self):
        self.shims('node', 'ruff')
        prof = self.profile()
        self.assertEqual(local._profile(prof, mise_gone=True), [REMOVED_BLOCK.format(prof)])
        self.assertEqual(prof.read_text(encoding='utf-8'), '')

    def test_mise_gone_keeps_the_block_for_claude_in_bin(self):
        self.shims('node')
        self.local_bin('claude')
        prof = self.profile()
        self.assertEqual(local._profile(prof, mise_gone=True), [kept(prof, 'so claude keeps working.')])

    def test_legacy_legion_block_kept_quotes_its_own_marks(self):
        self.local_bin('claude')
        prof = self.profile(LEGACY)
        self.assertEqual(local._profile(prof), [kept(prof, 'so claude keeps working.', '# legion: mise shims', '# legion: end mise shims')])
        self.assertEqual(prof.read_text(encoding='utf-8'), LEGACY)

    def test_legacy_legion_block_removed_when_not_in_use(self):
        prof = self.profile(f'alias x=1\n{LEGACY}')
        self.assertEqual(local._profile(prof), [REMOVED_BLOCK.format(prof)])
        self.assertEqual(prof.read_text(encoding='utf-8'), 'alias x=1\n')

    @unittest.skipIf(os.name == 'nt', 'the shell profile block is a POSIX profile')
    def test_block_with_homebrew_folder_kept_while_brew_is_there(self):
        brew = put(self.tmp / 'brew-bin', 'brew', 'git')
        prof = self.profile(brew_block(brew))
        self.assertEqual(local._profile(prof), [kept(prof, FOLDERS)])
        self.assertEqual(prof.read_text(encoding='utf-8'), brew_block(brew))

    @unittest.skipIf(os.name == 'nt', 'the shell profile block is a POSIX profile')
    def test_block_with_homebrew_folder_removed_once_brew_folder_is_empty(self):
        brew = put(self.tmp / 'brew-bin')
        prof = self.profile(brew_block(brew))
        self.assertEqual(local._profile(prof), [REMOVED_BLOCK.format(prof)])
        self.assertEqual(prof.read_text(encoding='utf-8'), '')


if __name__ == '__main__':
    unittest.main()
