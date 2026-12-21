"""install.ps1 Install-ClaudeCode: installer output stays out of its return value, and how Claude Code was installed
is recorded. The download and npm are replaced, so nothing is fetched or installed."""
import os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'install.ps1'
PS = shutil.which('powershell') or shutil.which('pwsh')
MARKER = b'if ($TestOnly) { return }'
FAIL = "function Save-Download([string]$Url, [string]$Path) { throw 'offline' }\n"
NPM = "function npm { Write-Output 'NPM-LEAK'; $global:LASTEXITCODE = 0 }\n"
# Registry and mise stubs: the shims folder is already on the user Path, so only Claude's own changes are recorded.
STUBS = ("function Test-MiseTools { $true }\n"
         "function Get-RegPath([string]$Scope) { if ($Scope -eq 'Machine') { $env:Path } else { '%LOCALAPPDATA%\\mise\\shims' } }\n"
         "function Set-UserRegPath([string]$Value) { }\n"
         "function Test-HookSh { $true }\n")


def official(code):
    """The official installer, replaced: prints LEAK-1, then exits with code."""
    return ("function Save-Download([string]$Url, [string]$Path) { "
            "Set-Content -LiteralPath $Path -Value \"Write-Output 'LEAK-1'; exit %d\" }\n" % code)


def ps(args, env):
    e = dict(os.environ)
    e.update(env)
    return subprocess.run([PS, '-NoProfile', '-ExecutionPolicy', 'Bypass'] + args,
                          capture_output=True, text=True, env=e, stdin=subprocess.DEVNULL, timeout=120)


@unittest.skipUnless(PS and os.name == 'nt', 'install.ps1 is the Windows installer')
class InstallClaudeCodePs1(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def isolated(self):
        return {'LEGION_HOME': str(self.tmp / 'legion'), 'CLAUDE_CONFIG_DIR': str(self.tmp / 'claude'),
                'LEGION_BIN': str(self.tmp / 'bin'), 'USERPROFILE': str(self.tmp)}

    def installer_args(self):
        f = self.tmp / 'args.txt'
        return f.read_text().strip() if f.exists() else ''

    def driver(self, body):
        """Dot-source install.ps1 for its functions only, then run body."""
        f = self.tmp / 'drv.ps1'
        f.write_text(". '%s' -TestOnly\n" % SCRIPT + body, encoding='ascii')
        r = ps(['-File', str(f)], {'LEGION_FAKE_MISSING': 'claude', **self.isolated()})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def bootstrap(self, replaced, missing):
        """Run a copy of install.ps1 with the registry, mise and download replaced by the given PowerShell."""
        py = self.tmp / 'python.ps1'  # a script, not .cmd: cmd.exe would expand %LOCALAPPDATA% in its arguments
        py.write_text("Set-Content -LiteralPath '%s' -Value ($args -join ' ')\nWrite-Output 'installer-ran'\n"
                      % (self.tmp / 'args.txt'), encoding='ascii')
        stubs = STUBS + "function Get-Python { '" + str(py) + "' }\n" + replaced
        copy = self.tmp / 'run' / 'install.ps1'
        copy.parent.mkdir(exist_ok=True)
        copy.write_bytes(SCRIPT.read_bytes().replace(MARKER, stubs.encode('ascii') + b'\n' + MARKER))
        return ps(['-File', str(copy), '-Yes'], {'LEGION_FAKE_MISSING': missing, **self.isolated()})

    def test_official_installer_output_is_not_the_return_value(self):
        out = self.driver(official(0) + "$r = Install-ClaudeCode\n'count=' + @($r).Count\n'value=' + $r\n"
                          "'how=' + $script:ClaudeHow\n")
        self.assertIn('LEAK-1', out)  # the installer's text still reaches the user
        for want in ('count=1', 'value=True', 'how=script'):
            self.assertIn(want, out)

    def test_npm_output_is_not_the_return_value(self):
        out = self.driver(FAIL + NPM + "$r = Install-ClaudeCode\n'count=' + @($r).Count\n'value=' + $r\n"
                          "'how=' + $script:ClaudeHow\n")
        self.assertIn('NPM-LEAK', out)
        for want in ('count=1', 'value=True', 'how=npm'):
            self.assertIn(want, out)

    def test_failing_official_installer_with_text_exits_non_zero(self):
        r = self.bootstrap(official(1), 'claude,npm')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('LEAK-1', r.stdout)
        self.assertIn('Problem: Claude Code could not be installed', r.stdout)
        self.assertEqual(self.installer_args(), '')  # the Python installer never ran

    def test_failing_official_installer_then_npm_records_npm(self):
        r = self.bootstrap(official(1) + NPM, 'claude')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('NPM-LEAK', r.stdout)
        self.assertEqual(self.installer_args(), '-m installer --yes --installed claude=npm')

    def test_official_installer_success_records_script(self):
        r = self.bootstrap(official(0), 'claude')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('LEAK-1', r.stdout)
        self.assertEqual(self.installer_args(), '-m installer --yes --installed claude=script')


if __name__ == '__main__':
    unittest.main()
