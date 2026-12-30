"""install.ps1 user Path order: the mise shims go before the Microsoft Store folder when its python is not real.
The registry is stubbed; the Store python is a stand-in for Get-PythonVersion (a real stub cannot be made as python.exe)."""
import os, re, shutil, tempfile, unittest
from pathlib import Path

from ps1_support import PS, REG_STUBS, driver

SHIMS = r'%LOCALAPPDATA%\mise\shims'
STORE = r'%LOCALAPPDATA%\Microsoft\WindowsApps'


def store_python(real):
    """Get-PythonVersion for the Store folder: a real Python (3.14.0) or the Store stub (no version)."""
    value = "'3.14.0'" if real else '$null'
    return ("function Get-PythonVersion([string]$Exe = 'python') {\n"
            "    if ($Exe -like '*WindowsApps*') { return %s }\n"
            "    return '3.14.0'\n}\n" % value)


@unittest.skipUnless(PS and os.name == 'nt', 'install.ps1 is the Windows installer')
class ShimsBeforeStore(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {'LOCALAPPDATA': str(self.tmp / 'Local'), 'USERPROFILE': str(self.tmp)}

    def add_shims(self, user, store=''):
        """Runs Add-UserPath -Before on a user Path: (returned value, writes made, the final user Path)."""
        r = driver(self.tmp, REG_STUBS + store + "$script:Reg['User'] = '%s'\n"
                   "'changed=' + (Add-UserPath '%s' -Before)\n'writes=' + $script:Writes\n"
                   "'user=' + $script:Reg['User']\n" % (user, SHIMS), self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = r.stdout
        return (re.search(r'changed=(\w+)', out).group(1), int(re.search(r'writes=(\d+)', out).group(1)),
                re.search(r'^user=(.*)$', out, re.M).group(1))

    def test_shims_go_before_store_folder_when_store_python_is_missing(self):
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};C:\\U2'), ('True', 1, f'C:\\U1;{SHIMS};{STORE};C:\\U2'))

    def test_shims_go_before_store_folder_when_store_python_is_the_stub(self):
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};C:\\U2', store_python(False)),
                         ('True', 1, f'C:\\U1;{SHIMS};{STORE};C:\\U2'))

    def test_shims_append_when_store_python_is_real(self):
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};C:\\U2', store_python(True)),
                         ('True', 1, f'C:\\U1;{STORE};C:\\U2;{SHIMS}'))

    def test_shims_append_when_there_is_no_store_entry(self):
        self.assertEqual(self.add_shims('C:\\U1;C:\\U2'), ('True', 1, f'C:\\U1;C:\\U2;{SHIMS}'))

    def test_store_lookalike_folder_is_not_the_store_entry(self):
        self.assertEqual(self.add_shims('C:\\Apps\\WindowsApps;C:\\U2', store_python(False)),
                         ('True', 1, f'C:\\Apps\\WindowsApps;C:\\U2;{SHIMS}'))

    def test_trailing_semicolon_kept_when_shims_go_before_store(self):
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};', store_python(False)), ('True', 1, f'C:\\U1;{SHIMS};{STORE};'))

    def test_shims_go_first_when_store_folder_is_first(self):
        self.assertEqual(self.add_shims(STORE, store_python(False)), ('True', 1, f'{SHIMS};{STORE}'))

    def test_trailing_semicolon_kept_when_shims_append(self):
        self.assertEqual(self.add_shims('C:\\U1;'), ('True', 1, f'C:\\U1;{SHIMS}'))

    def test_shims_already_on_path_are_not_moved(self):
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};{SHIMS}', store_python(False)),
                         ('False', 0, f'C:\\U1;{STORE};{SHIMS}'))

    def test_later_entry_with_a_real_python_or_node_file_makes_shims_append(self):
        for tool in ('python.exe', 'python.bat', 'python.cmd', 'node.exe', 'node.cmd'):
            with self.subTest(tool=tool):
                folder = self.tmp / f'later-{tool}'
                folder.mkdir()
                (folder / tool).write_bytes(b'')
                self.assertEqual(self.add_shims(f'C:\\U1;{STORE};{folder}', store_python(False)),
                                 ('True', 1, f'C:\\U1;{STORE};{folder};{SHIMS}'))

    def test_quoted_later_entry_with_python_makes_shims_append(self):
        folder = self.tmp / 'quoted'
        folder.mkdir()
        (folder / 'python.exe').write_bytes(b'')
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};"{folder}\\"', store_python(False)),
                         ('True', 1, f'C:\\U1;{STORE};"{folder}\\";{SHIMS}'))

    def test_later_entry_with_variables_and_a_trailing_backslash_is_expanded(self):
        folder = self.tmp / 'bin'
        folder.mkdir()
        (folder / 'python.exe').write_bytes(b'')
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};%USERPROFILE%\\bin\\', store_python(False)),
                         ('True', 1, f'C:\\U1;{STORE};%USERPROFILE%\\bin\\;{SHIMS}'))

    def test_later_entry_on_a_missing_drive_does_not_stop_the_shims_going_before_store(self):
        free = next((d for d in 'ZYXWVUTSRQPONMLKJIHGFEBA' if not os.path.exists(d + ':\\')), None)
        if free is None: self.skipTest('every drive letter is in use')
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};{free}:\\tools', store_python(False)),
                         ('True', 1, f'C:\\U1;{SHIMS};{STORE};{free}:\\tools'))

    def test_quoted_store_entry_is_recognised(self):
        self.assertEqual(self.add_shims(f'C:\\U1;"{STORE}\\"', store_python(False)), ('True', 1, f'C:\\U1;{SHIMS};"{STORE}\\"'))

    def test_windows_is_told_that_the_path_changed(self):
        # Tests replace Set-UserRegPath, so only its text can be checked: without this call new terminals keep the old Path.
        text = (Path(__file__).resolve().parents[1] / 'install.ps1').read_text(encoding='utf-8')
        body = text[text.index('function Set-UserRegPath'):text.index('function Test-StorePython')]
        self.assertGreater(body.find("SetEnvironmentVariable('SOLIS_PATH_CHANGED', [NullString]::Value, 'User')"),
                           body.find("SetValue('Path'"))

    def test_blank_later_entries_are_ignored(self):
        self.assertEqual(self.add_shims(f'C:\\U1;{STORE};;C:\\U2', store_python(False)),
                         ('True', 1, f'C:\\U1;{SHIMS};{STORE};;C:\\U2'))

    def test_python_before_store_does_not_hold_the_shims_back(self):
        folder = self.tmp / 'earlier'
        folder.mkdir()
        (folder / 'python.exe').write_bytes(b'')
        self.assertEqual(self.add_shims(f'{folder};{STORE}', store_python(False)),
                         ('True', 1, f'{folder};{SHIMS};{STORE}'))

    def test_claude_folder_still_appends_after_store_folder(self):
        bin_dir = self.tmp / '.local' / 'bin'
        bin_dir.mkdir(parents=True)
        (bin_dir / 'claude.exe').write_bytes(b'')
        r = driver(self.tmp, REG_STUBS + store_python(False) + "$script:Reg['User'] = '%s'\n"
                   "Add-ClaudePath\n'user=' + $script:Reg['User']\n" % f'C:\\U1;{STORE}', self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f'user=C:\\U1;{STORE};%USERPROFILE%\\.local\\bin', r.stdout)


if __name__ == '__main__':
    unittest.main()
