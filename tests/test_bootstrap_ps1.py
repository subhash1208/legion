"""Tests for install.ps1. Nothing here installs anything or touches the real
registry or user Path: functions that do are replaced inside a driver script."""
import os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'install.ps1'
PS = shutil.which('powershell') or shutil.which('pwsh')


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

    def test_script_parses(self):
        out = self.driver(
            "$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e)\n"
            "Write-Output \"errors=$($e.Count)\"\n" % SCRIPT)
        self.assertIn('errors=0', out)

    def test_dry_run_with_nothing_installed_lists_winget_ids(self):
        r = ps(['-File', str(SCRIPT), '-DryRun'], env={'LEGION_FAKE_MISSING': 'git,mise,claude'})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for s in ('winget install --id Git.Git', 'winget install jdx.mise',
                  'mise use -g node@24 python@3.13', 'python -m installer --dry-run'):
            self.assertIn(s, r.stdout)
        self.assertNotIn('Python.Python.3.13', r.stdout)
        self.assertNotIn('OpenJS.NodeJS', r.stdout)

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

    def test_hook_python_check_uses_fresh_process(self):
        shims = self.tmp / 'shims'
        self.stub_python(shims, 'Python 3.13.1')
        sysdir = os.environ.get('SystemRoot', r'C:\Windows') + r'\System32'
        setup = "$script:Reg['Machine'] = '%s'\n" % sysdir
        good = self.driver(setup + "$script:Reg['User'] = '%s'\n'ok=' + (Test-HookPython)\n" % shims)
        self.assertIn('ok=True', good)
        bad = self.driver(setup + "$script:Reg['User'] = 'C:\\Nowhere'\n'ok=' + (Test-HookPython)\n")
        self.assertIn('ok=False', bad)
        self.assertIn('Problem:', bad)

    def test_hook_python_accepts_an_earlier_310_plus(self):
        # the Machine Path comes first in a new terminal; any 3.10+ there is fine for the hooks (seen on CI)
        shims, system = self.tmp / 'shims', self.tmp / 'system'
        self.stub_python(shims, 'Python 3.13.1')
        sysdir = os.environ.get('SystemRoot', r'C:\Windows') + r'\System32'
        for found, ok in (('Python 3.11.9', 'True'), ('Python 3.8.10', 'False')):
            self.stub_python(system, found)
            out = self.driver("$script:Reg['Machine'] = '%s;%s'\n$script:Reg['User'] = '%s'\n'ok=' + (Test-HookPython)\n"
                              % (sysdir, system, shims))
            self.assertIn('ok=' + ok, out, found)
            if ok == 'False': self.assertIn('3.8.10', out)  # says what the new terminal found

    def test_claude_install_is_download_then_run(self):
        r = ps(['-File', str(SCRIPT), '-DryRun'], env={'LEGION_FAKE_MISSING': 'claude'})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r'Invoke-WebRequest https://claude\.ai/install\.ps1 -OutFile \S+\.ps1')
        self.assertRegex(r.stdout, r'powershell -ExecutionPolicy Bypass -File \S+\.ps1')
        self.assertIn('npm install -g @anthropic-ai/claude-code', r.stdout)

    def test_claude_install_failure_prints_docs(self):
        out = self.driver(
            "$env:LEGION_FAKE_MISSING = 'npm'\n"
            "function Save-Download { throw 'offline' }\n"
            "'ok=' + (Install-ClaudeCode)\n")
        self.assertIn('ok=False', out)
        self.assertIn('https://code.claude.com/docs/en/setup', out)

    def test_no_yes_non_interactive_installs_nothing(self):
        r = ps(['-NonInteractive', '-File', str(SCRIPT)], env={'LEGION_FAKE_MISSING': 'git,mise,claude'})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('-Yes', r.stdout)
        self.assertNotIn('Running:', r.stdout)

    def test_no_invoke_expression_in_script(self):
        text = SCRIPT.read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'(?i)\b(iex|irm)\b|Invoke-Expression', text))
        self.assertIsNone(re.search(r'(?i)\|\s*(powershell|pwsh)', text))

    def test_winget_missing_prints_pages(self):
        r = ps(['-File', str(SCRIPT), '-DryRun'], env={'LEGION_FAKE_MISSING': 'git,mise,winget'})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('https://git-scm.com/download/win', r.stdout)
        self.assertIn('https://mise.jdx.dev/installing-mise.html', r.stdout)
        self.assertEqual(r.stderr.strip(), '')


if __name__ == '__main__':
    unittest.main()
