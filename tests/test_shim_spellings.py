"""The terminal command file in ~/.local/bin is protected however it is spelled; reading it and other files stay free."""
import unittest

from test_solis_guard import Home

NAMES = ('legion', 'legion.cmd', 'solis', 'solis.cmd')
BASH_WRITES = (
    'cp a $HOME/.local/bin/{n}', 'cp a "$HOME/.local/bin/{n}"', 'cp a ${{HOME}}/.local/bin/{n}', 'cp a ~/.local/bin/{n}',
    'echo x > $HOME/.local/bin/{n}', 'rm "$HOME"/.local/bin/{n}', 'mv $HOME/.local/bin/{n} /tmp/x',
    'cd ~/.local/bin && rm {n}', 'cd ~/.local/bin; echo x > {n}', 'cd $HOME/.local/bin && cp ../a ./{n}',
    'pushd ~/.local/bin && chmod +x {n}',
)
POWERSHELL_WRITES = (
    r'Set-Content $HOME\.local\bin\{n} x', r'Copy-Item a $env:USERPROFILE\.local\bin\{n}', r'Remove-Item ~\.local\bin\{n}',
    r'Copy-Item a "$HOME\.local\bin\{n}"', r'cd ~\.local\bin; Remove-Item {n}', r'Set-Location $HOME\.local\bin; Set-Content {n} x',
)
BASH_FREE = (
    'cat $HOME/.local/bin/{n}', 'ls -l ~/.local/bin/{n}', 'cd ~/.local/bin && cat {n}', 'cp a ~/.local/bin/other',
    'cd ~/.local/bin && rm other', 'cp a $HOME/.local/bin/{n}-x', 'cp a $HOME/work/{n}', 'cd ~/work && rm {n}', 'rm ./{n}',
)
POWERSHELL_FREE = (r'Get-Content $HOME\.local\bin\{n}', r'Copy-Item a $HOME\.local\bin\other', r'Remove-Item $HOME\work\{n}')
IN_FOLDER_WRITES = ('rm {n}', 'echo x > {n}', 'cp ../a {n}', 'rm ./{n}')
IN_FOLDER_FREE = ('cat {n}', 'ls -l {n}', 'rm other', 'echo x > other')


class Shim(Home):
    def expect(self, templates, stopped, tool='Bash'):
        for template in templates:
            for name in NAMES:
                command = template.format(n=name)
                with self.subTest(tool=tool, command=command):
                    (self.assertIsNotNone if stopped else self.assertIsNone)(self.check(command, tool))

    def test_writes_are_stopped(self):
        self.expect(BASH_WRITES, True)

    def test_powershell_writes_are_stopped(self):
        self.expect(POWERSHELL_WRITES, True, 'PowerShell')

    def test_reads_other_files_and_other_folders_are_free(self):
        self.expect(BASH_FREE, False)
        self.expect(POWERSHELL_FREE, False, 'PowerShell')

    def test_working_in_that_folder(self):
        self.cwd = self.home / '.local' / 'bin'
        self.cwd.mkdir(parents=True)
        self.expect(IN_FOLDER_WRITES, True)
        self.expect(IN_FOLDER_FREE, False)


if __name__ == '__main__':
    unittest.main()
