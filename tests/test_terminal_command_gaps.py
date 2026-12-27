"""Terminal-command gaps (both names, .cmd too): copies into the bin folder, a cd with no argument, find that writes,
and the bin folders and homes protected together. In process; temp home only."""
import os, unittest

from test_solis_guard import Home
from _hooklib import Ask

NAMES = ('legion', 'solis', 'legion.cmd', 'solis.cmd')
COPIES = ('cp /tmp/{c} {f}', 'mv /tmp/{c} {f}', 'install -m755 /tmp/{c} {f}', 'cp -t {f} /tmp/{c}')
FIND_ASKS = (
    'find BIN -name {c} -delete', 'find BIN -name {c} -exec rm {} \\;', 'find BIN -name {c} -fprint /tmp/x',
    'find BIN/.. -name {c} -delete', 'find BIN -iname {c} -delete', 'find BIN -path "*/bin/{c}" -delete',
    'find BIN -regex ".*{c}" -delete', 'sudo find BIN -name {c} -delete', '/usr/bin/find BIN -name {c} -delete',
    'command find BIN -name {c} -delete', 'env X=1 find BIN -name {c} -delete', 'if true; then find BIN -name {c} -delete; fi',
    '{ find BIN -name {c} -delete; }', '! find BIN -name {c} -delete', 'bash -c "find BIN -name {c} -delete"',
    'sh -c "find BIN -name {c} -delete"',
)
FIND_SILENT = ("find . -name '*.pyc' -delete", 'find BIN -name {c}', 'echo find BIN -name {c} -delete', 'ls BIN | grep {c}')
BASH_CD = ('cd && rm .local/bin/{c}', 'cd; mv /tmp/x .local/bin/{c}', 'cd ~ && cp /tmp/x .local/bin/{c}')
POWERSHELL_CD = (r'cd && Remove-Item .local\bin\{c}', r'cd; Move-Item x .local\bin\{c}', r'Set-Location; Copy-Item x .local\bin\{c}')
POWERSHELL_COPY = (r'Copy-Item /tmp/{c} ~\.local\bin\ ', r'Copy-Item /tmp/{c} ~\.local\bin', r'Copy-Item /tmp/{c} $HOME\.local\bin\ ')


def kind(found):
    return 'silent' if found is None else 'ask' if isinstance(found, Ask) else 'block'


class GapCommands(Home):
    def setUp(self):
        super().setUp()
        for name in ('LEGION_HOME', 'LEGION_BIN'):
            os.environ.pop(name, None)

    def expect(self, commands, want, tool='Bash'):
        for command in commands:
            with self.subTest(tool=tool, command=command):
                self.assertEqual(kind(self.check(command, tool)), want)

    def bases(self):
        return ('~', self.home.as_posix())

    def test_copy_into_the_bin_folder_asks(self):
        folders = ('~/.local/bin/', '~/.local/bin', '$HOME/.local/bin/', '${HOME}/.local/bin/',
                   self.home.as_posix() + '/.local/bin/', self.home.as_posix() + '/.local/bin')
        self.expect([t.replace('{c}', n).replace('{f}', f) for t in COPIES for n in NAMES for f in folders], 'ask')

    def test_copy_into_the_bin_folder_with_powershell_asks(self):
        self.expect([t.replace('{c}', n) for t in POWERSHELL_COPY for n in NAMES], 'ask', 'PowerShell')

    def test_another_file_into_the_bin_folder_is_silent(self):
        self.expect(['cp /tmp/x ~/.local/bin/', 'cp /tmp/x ~/.local/bin/other', 'cp /tmp/x $HOME/.local/bin/other',
                     'ls ~/.local/bin | grep solis', 'ls ~/.local/bin | grep legion'], 'silent')
        self.expect([r'Copy-Item /tmp/x ~\.local\bin\other', r'Copy-Item /tmp/x ~\.local\bin\ '], 'silent', 'PowerShell')

    def test_files_of_the_bin_folder_piped_into_a_change_ask(self):
        folder = r'~\.local\bin'
        self.expect([f'Get-ChildItem {folder} | Where-Object Name -like "solis*" | Remove-Item', f'gci {folder} | Remove-Item',
                     f'Get-ChildItem {folder} | Where-Object {{ $_.Name -match "legion" }} | Remove-Item',
                     f'gci {folder} -Filter legion* | ri -Force', f'dir {folder} | % {{ del $_ }}',
                     f'Get-ChildItem {folder} | Move-Item -Destination C:/x'], 'ask', 'PowerShell')
        self.expect(['ls ~/.local/bin | xargs rm', 'ls ~/.local/bin | grep solis | xargs rm', 'ls ~/.local/bin/ | grep "leg.*" | xargs -n1 rm'], 'ask')

    def test_a_bare_bin_folder_after_a_cd_and_a_whole_folder_copied_ask(self):
        self.expect(['cd ~/.local && cp /tmp/solis bin', 'cd ~/.local; mv /tmp/legion bin', 'cp /tmp/x/* ~/.local/bin/',
                     'cp -r build/s* $HOME/.local/bin'], 'ask')

    def test_the_bin_folder_in_a_path_list_is_silent(self):
        self.expect(['export PATH="$HOME/.local/bin:$PATH" && which solis', 'PATH="$HOME/.local/bin:$PATH" solis run status',
                     'export PATH=~/.local/bin:$PATH; solis --version', 'cd ~/work && cp /tmp/solis-notes.md bin',
                     'cp dist/*.sh ~/.local/bin/', 'mkdir -p ~/.local/bin && echo "$(date)"', 'cp "$(which tool)" ~/.local/bin/',
                     'tar -xzf t.tgz -C ~/.local/bin && v=$(date)'], 'silent')

    def test_harmless_pipes_near_the_bin_folder_are_silent(self):
        self.expect([r'Get-ChildItem ~\.local\bin | Select-Object Name', r'gci C:\x\build | Remove-Item',
                     r'Get-ChildItem ~\.local\bin | Select-String solis'], 'silent', 'PowerShell')
        self.expect(['ls ~/.local/bin | wc -l', 'ls build | xargs rm', 'ls ~/.local/bin | grep "sol*"'], 'silent')

    def test_cd_without_argument_then_a_relative_bin_path_blocks(self):
        self.expect([t.replace('{c}', n) for t in BASH_CD for n in NAMES], 'block')
        self.expect([t.replace('{c}', n) for t in POWERSHELL_CD for n in NAMES[:2]], 'block', 'PowerShell')

    def test_find_that_writes_in_the_bin_folder_or_above_asks(self):
        self.expect([t.replace('BIN', b + '/.local/bin').replace('{c}', n) for t in FIND_ASKS for n in NAMES
                     for b in self.bases()], 'ask')

    def test_find_that_only_prints_or_is_elsewhere_is_silent(self):
        self.expect([t.replace('BIN', '~/.local/bin').replace('{c}', n) for t in FIND_SILENT for n in NAMES], 'silent')


class SeveralFoldersProtected(Home):
    def setUp(self):
        super().setUp()
        for name in ('LEGION_HOME', 'LEGION_BIN'):
            os.environ.pop(name, None)

    def test_three_bin_folders_are_protected_together(self):
        os.environ['SOLIS_BIN'] = str(self.home / 'custom-solis')
        os.environ['LEGION_BIN'] = str(self.home / 'custom-legion')
        for folder in ('custom-solis', 'custom-legion', '.local/bin'):
            for name in ('solis', 'legion'):
                with self.subTest(folder=folder, name=name):
                    self.assertEqual(kind(self.check(f'rm {self.home.as_posix()}/{folder}/{name}')), 'block')

    def test_both_homes_are_protected_when_both_variables_are_set(self):
        os.environ['SOLIS_HOME'] = str(self.home / 'custom-solis-home')
        os.environ['LEGION_HOME'] = str(self.home / 'custom-legion-home')
        for folder in ('custom-solis-home', 'custom-legion-home'):
            with self.subTest(folder=folder):
                self.assertEqual(kind(self.check(f'echo x > {self.home.as_posix()}/{folder}/security.json')), 'block')


if __name__ == '__main__':
    unittest.main()
