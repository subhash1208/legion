"""Tests for install.ps1. Nothing here installs anything or touches the real
registry or user Path: functions that do are replaced inside a driver script."""
import os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'install.ps1'
PS = shutil.which('powershell') or shutil.which('pwsh')
MARKER = b'if ($TestOnly) { return }'
# Stubs inserted before the main block of a copy of install.ps1: no mise, registry, winget or installer.
STUBS = (
    "function Test-MiseTools {{ {ready} }}\n"
    "$script:Reg = @{{ Machine = 'C:\\M'; User = '{user}' }}\n"
    "function Get-RegPath([string]$Scope) {{ $script:Reg[$Scope] }}\n"
    "function Set-UserRegPath([string]$Value) {{ $script:Reg['User'] = $Value }}\n"
    "function Test-HookSh {{ $true }}\n"
    "function Get-Python {{ '{py}' }}\n"
    "function mise {{ Add-Content -LiteralPath '{log}' -Value ($args -join ' '); $global:LASTEXITCODE = 0 }}\n"
)
WINGET_STUB = "function Install-WithWinget([string]$Why, [string]$Name, [string]$Link, [string[]]$WingetArgs) {{ Write-Host 'stub winget' }}\n"
# The Python installer stand-in: a script, not a .cmd, because cmd.exe would expand %LOCALAPPDATA% in its arguments.
PY_PS1 = "Set-Content -LiteralPath '{args}' -Value ($args -join ' ')\nWrite-Output 'installer-ran'\n"


def ps(args, env=None, **kw):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run([PS, '-NoProfile', '-ExecutionPolicy', 'Bypass'] + args,
                          capture_output=True, text=True, env=e, stdin=subprocess.DEVNULL, timeout=120, **kw)


@unittest.skipUnless(PS and os.name == 'nt', 'install.ps1 is the Windows installer')
class BootstrapPs1(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def driver(self, body):
        """Dot-source the script's functions with registry access stubbed, run body."""
        f = self.tmp / 'drv.ps1'
        f.write_text(
            ". '%s' -TestOnly\n"
            "$script:Reg = @{ Machine = 'C:\\Windows\\System32;C:\\M'; User = 'C:\\U1;%%USERPROFILE%%\\bin' }\n"
            "$script:Writes = 0\n"
            "function Get-RegPath([string]$Scope) { $script:Reg[$Scope] }\n"
            "function Set-UserRegPath([string]$Value) { $script:Reg['User'] = $Value; $script:Writes++ }\n"
            % SCRIPT + body, encoding='ascii')
        r = ps(['-File', str(f)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def stub_python(self, folder, text, code=0):
        folder.mkdir(exist_ok=True)
        (folder / 'python.cmd').write_text('@echo off\r\necho %s\r\nexit /b %d\r\n' % (text, code), encoding='ascii')

    def isolated(self):
        """Solis, Claude and bin folders under the temp folder, so no run can reach the real home."""
        return {'SOLIS_HOME': str(self.tmp / 'solis'), 'CLAUDE_CONFIG_DIR': str(self.tmp / 'claude'), 'SOLIS_BIN': str(self.tmp / 'bin')}

    def installer_args(self):
        """What the copied script passed to the Python installer ('' when it did not run it)."""
        f = self.tmp / 'py' / 'args.txt'
        return f.read_text().strip() if f.exists() else ''

    def copy_run(self, args, ready, missing='none', user='', winget=False):
        """Run a copy of install.ps1 whose mise, registry and installer calls are stubbed (winget too when asked)."""
        py = self.tmp / 'py'
        py.mkdir(exist_ok=True)
        (py / 'python.ps1').write_text(PY_PS1.format(args=py / 'args.txt'), encoding='ascii')
        stubs = STUBS.format(ready='$true' if ready else '$false', user=user,
                             py=str(py / 'python.ps1'), log=str(self.tmp / 'mise.log'))
        if winget:
            stubs += WINGET_STUB
        src = SCRIPT.read_bytes()
        self.assertIn(MARKER, src)
        copy = self.tmp / 'run' / 'install.ps1'
        copy.parent.mkdir(exist_ok=True)
        copy.write_bytes(src.replace(MARKER, stubs.encode('ascii') + MARKER))
        return ps(['-File', str(copy), *args],
                  env={'SOLIS_FAKE_MISSING': missing, 'USERPROFILE': str(self.tmp), **self.isolated()})

    def mise_calls(self):
        log = self.tmp / 'mise.log'
        return log.read_text().splitlines() if log.exists() else []

    def mise_on_path(self, node=None, python=''):
        """Folder holding a fake mise.cmd whose `current` prints the given versions (no file when node is None)."""
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        if node is not None:
            (folder / 'mise.cmd').write_text(
                '@echo off\r\n'
                'if "%%3"=="current" if "%%4"=="node" echo %s\r\n'
                'if "%%3"=="current" if "%%4"=="python" echo %s\r\n' % (node, python), encoding='ascii')
        return folder

    def test_script_parses(self):
        out = self.driver(
            "$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e)\n"
            "Write-Output \"errors=$($e.Count)\"\n" % SCRIPT)
        self.assertIn('errors=0', out)

    def test_dry_run_with_nothing_installed_lists_winget_ids(self):
        r = self.copy_run(['-DryRun'], ready=False, missing='git,mise,claude')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for s in ('winget install --id Git.Git', 'winget install jdx.mise',
                  'Would run: mise use -g node@26 python@3.14', 'python -m installer --dry-run'):
            self.assertIn(s, r.stdout)
        self.assertNotIn('Python.Python.3.13', r.stdout)
        self.assertNotIn('OpenJS.NodeJS', r.stdout)

    def test_dry_run_mise_ready_has_no_mise_use_line(self):
        r = self.copy_run(['-DryRun'], ready=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('mise use', r.stdout)

    def test_dry_run_mise_not_ready_would_run_mise_use(self):
        r = self.copy_run(['-DryRun'], ready=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('Getting ready', r.stdout)
        self.assertIn('Would run: mise use -g node@26 python@3.14', r.stdout)

    def test_test_mise_tools_reads_current_versions(self):
        cases = [('26.5.0', '3.14.6', 'True'), ('126.0.0', '3.14.6', 'False'), ('22.1.0', '3.14.6', 'False'),
                 ('26.5.0', '3.13.1', 'False'), ('26.5.0', '', 'False'), ('26.5.0', '3.140.0', 'False'),
                 (None, '', 'False')]
        for node, python, want in cases:
            with self.subTest(node=node, python=python):
                folder = self.mise_on_path(node, python)
                out = self.driver("$env:Path = '%s'\n'ready=' + (Test-MiseTools)\n" % folder)
                self.assertIn('ready=' + want, out)

    def test_ready_nothing_changed_says_checked_without_note(self):
        r = self.copy_run([], ready=True, user=r'%LOCALAPPDATA%\mise\shims')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('Getting ready', r.stdout)
        self.assertIn('Checked. Node 26 and Python 3.14 are ready, and the mise folder is on your Path.', r.stdout)
        self.assertNotIn('Note:', r.stdout)
        self.assertEqual(self.mise_calls(), [])
        self.assertEqual(self.installer_args(), '-m installer')  # nothing installed or added: nothing recorded

    def test_summary_line_is_not_followed_by_a_blank_line(self):
        for user, want in ((r'%LOCALAPPDATA%\mise\shims', 'Checked.'), ('', 'Done.')):
            with self.subTest(want=want):
                lines = self.copy_run([], ready=True, user=user).stdout.splitlines()
                i = next(n for n, line in enumerate(lines) if line.startswith(want))
                self.assertTrue(i + 1 == len(lines) or lines[i + 1].strip(), lines[i:i + 2])

    def test_ready_path_missing_says_done_added_folder_with_note(self):
        r = self.copy_run([], ready=True, user='')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        done = [l.strip() for l in r.stdout.splitlines() if l.startswith('Done.')]
        self.assertEqual(done, ['Done. Added the mise folder to your user Path.'])
        self.assertIn('Note: after this finishes, open a NEW terminal window', r.stdout)
        self.assertEqual(self.mise_calls(), [])
        self.assertEqual(self.installer_args(), r'-m installer --path-added %LOCALAPPDATA%\mise\shims')

    def test_claude_folder_added_is_named_in_done_line(self):
        (self.tmp / '.local' / 'bin').mkdir(parents=True)
        (self.tmp / '.local' / 'bin' / 'claude.exe').write_bytes(b'')
        r = self.copy_run([], ready=True, user=r'%LOCALAPPDATA%\mise\shims')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        done = [l.strip() for l in r.stdout.splitlines() if l.startswith('Done.')]
        self.assertEqual(done, ["Done. Added Claude Code's folder to your user Path."])
        self.assertEqual(self.installer_args(), r'-m installer --path-added %USERPROFILE%\.local\bin')

    def test_not_ready_runs_mise_use_once_and_summarises_each_part(self):
        r = self.copy_run([], ready=False, user='')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.mise_calls(), ['use -g node@26 python@3.14'])
        done = [l.strip() for l in r.stdout.splitlines() if l.startswith('Done.')]
        self.assertEqual(done, ['Done. Installed Node 26 and Python 3.14. Added the mise folder to your user Path.'])
        self.assertIn('Note:', r.stdout)
        self.assertEqual(self.installer_args(), r'-m installer --installed mise_tools=yes --path-added %LOCALAPPDATA%\mise\shims')

    def test_missing_git_says_installed_missing_tools_with_note(self):
        r = self.copy_run(['-Yes'], ready=True, missing='git', user=r'%LOCALAPPDATA%\mise\shims', winget=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('stub winget', r.stdout)
        self.assertIn('Done. Installed the missing tools.', r.stdout)
        self.assertIn('Note:', r.stdout)
        self.assertEqual(self.installer_args(), '-m installer --yes --installed git=winget')

    def test_missing_mise_records_mise_winget(self):
        r = self.copy_run(['-Yes'], ready=True, missing='mise', user=r'%LOCALAPPDATA%\mise\shims', winget=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.installer_args(), '-m installer --yes --installed mise=winget')

    def test_store_python_stub_not_trusted(self):
        self.stub_python(self.tmp / 'store', 'Python was not found; run from the Microsoft Store', 0)
        self.stub_python(self.tmp / 'fail', 'x', 9009)
        self.stub_python(self.tmp / 'good', 'Python 3.13.1')
        out = self.driver(
            "'store=' + (Test-Python '%(a)s')\n'fail=' + (Test-Python '%(b)s')\n'good=' + (Test-Python '%(c)s')\n"
            % {'a': self.tmp / 'store' / 'python.cmd', 'b': self.tmp / 'fail' / 'python.cmd',
               'c': self.tmp / 'good' / 'python.cmd'})
        self.assertIn('store=False', out)
        self.assertIn('fail=False', out)
        self.assertIn('good=True', out)

    def test_shims_added_to_user_path_once(self):
        out = self.driver(
            "$m = $script:Reg['Machine']\n"
            "'first=' + (Add-UserPath '%LOCALAPPDATA%\\mise\\shims')\n"
            "'second=' + (Add-UserPath '%LOCALAPPDATA%\\mise\\shims')\n"
            "'writes=' + $script:Writes\n'user=' + $script:Reg['User']\n"
            "'machine_same=' + ($m -eq $script:Reg['Machine'])\n")
        self.assertIn('first=True', out)
        self.assertIn('second=False', out)
        self.assertIn('writes=1', out)
        self.assertIn('user=C:\\U1;%USERPROFILE%\\bin;%LOCALAPPDATA%\\mise\\shims', out)
        self.assertIn('machine_same=True', out)

    def test_claude_folder_added_to_path_once(self):
        # Claude Code's Windows installer puts claude.exe in %USERPROFILE%\.local\bin (seen on CI)
        bin_dir = self.tmp / '.local' / 'bin'
        bin_dir.mkdir(parents=True)
        (bin_dir / 'claude.exe').write_bytes(b'')
        out = self.driver("$env:USERPROFILE = '%s'\nAdd-ClaudePath\nAdd-ClaudePath\n"
                          "'writes=' + $script:Writes\n'user=' + $script:Reg['User']\n'path=' + $env:Path\n" % self.tmp)
        self.assertIn('writes=1', out)
        self.assertIn('%USERPROFILE%\\.local\\bin', out)
        self.assertIn(str(bin_dir), out)  # this session finds claude right away

    def test_no_claude_no_path_change(self):
        out = self.driver("$env:USERPROFILE = '%s'\nAdd-ClaudePath\n'writes=' + $script:Writes\n" % self.tmp)
        self.assertIn('writes=0', out)

    def test_path_refreshed_after_install(self):
        out = self.driver(
            "$script:Reg['User'] = 'C:\\OnlyInRegistry'\nUpdate-SessionPath\n'path=' + $env:Path\n")
        self.assertIn('C:\\OnlyInRegistry', out)
        self.assertIn('C:\\M', out)

    def test_auto_update_switch_reaches_python_installer(self):
        r = ps(['-File', str(SCRIPT), '-DryRun', '-AutoUpdate'], env={'SOLIS_FAKE_MISSING': 'git,mise,claude', **self.isolated()})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('python -m installer --dry-run --auto-update', r.stdout)

    def test_claude_install_is_download_then_run(self):
        r = ps(['-File', str(SCRIPT), '-DryRun'], env={'SOLIS_FAKE_MISSING': 'claude', **self.isolated()})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r'Invoke-WebRequest https://claude\.ai/install\.ps1 -OutFile \S+\.ps1')
        self.assertRegex(r.stdout, r'powershell -ExecutionPolicy Bypass -File \S+\.ps1')
        self.assertIn('npm install -g @anthropic-ai/claude-code', r.stdout)

    def test_claude_install_failure_prints_docs(self):
        out = self.driver(
            "$env:SOLIS_FAKE_MISSING = 'npm'\n"
            "function Save-Download { throw 'offline' }\n"
            "'ok=' + (Install-ClaudeCode)\n")
        self.assertIn('ok=False', out)
        self.assertIn('https://code.claude.com/docs/en/setup', out)

    def test_hook_sh_found_next_to_git_in_custom_folder(self):
        # Git installed in a custom folder (D:\Git) with sh only under usr\bin
        git_root = self.tmp / 'Git'
        (git_root / 'cmd').mkdir(parents=True)
        (git_root / 'cmd' / 'git.exe').write_bytes(b'')
        (git_root / 'usr' / 'bin').mkdir(parents=True)
        (git_root / 'usr' / 'bin' / 'sh.exe').write_bytes(b'')
        out = self.driver(
            "$env:Path = '%s;C:\\Windows\\System32'\n"
            "$env:ProgramFiles = '%s'\n${env:ProgramFiles(x86)} = '%s'\n"
            "$env:LOCALAPPDATA = '%s'\n"
            "'found=' + (Test-HookSh)\n" % (git_root / 'cmd', self.tmp / 'nope', self.tmp / 'nope', self.tmp / 'nope'))
        self.assertIn('found=True', out)

    def test_no_yes_non_interactive_installs_nothing(self):
        r = ps(['-NonInteractive', '-File', str(SCRIPT)], env={'SOLIS_FAKE_MISSING': 'git,mise,claude', **self.isolated()})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('-Yes', r.stdout)
        self.assertNotIn('Running:', r.stdout)

    def test_no_invoke_expression_in_script(self):
        text = SCRIPT.read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'(?i)\b(iex|irm)\b|Invoke-Expression', text))
        self.assertIsNone(re.search(r'(?i)\|\s*(powershell|pwsh)', text))

    def test_winget_missing_prints_pages(self):
        r = ps(['-File', str(SCRIPT), '-DryRun'], env={'SOLIS_FAKE_MISSING': 'git,mise,winget', **self.isolated()})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('https://git-scm.com/download/win', r.stdout)
        self.assertIn('https://mise.jdx.dev/installing-mise.html', r.stdout)
        self.assertEqual(r.stderr.strip(), '')


if __name__ == '__main__':
    unittest.main()
