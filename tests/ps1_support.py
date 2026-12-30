"""Shared helpers for the install.ps1 tests: the PowerShell runner, a driver that loads only the functions, and a stub copy. Not a test module."""
import os, shutil, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'install.ps1'
PS = shutil.which('powershell') or shutil.which('pwsh')
MARKER = b'if ($TestOnly) { return }'
# Registry stubs: the user Path lives in $script:Reg and every write is counted.
REG_STUBS = (
    "$script:Reg = @{ Machine = 'C:\\M'; User = '' }\n"
    "$script:Writes = 0\n"
    "function Get-RegPath([string]$Scope) { $script:Reg[$Scope] }\n"
    "function Set-UserRegPath([string]$Value) { $script:Reg['User'] = $Value; $script:Writes++ }\n"
)


def ps(args, env=None, **kw):
    """Run PowerShell with a copy of the environment; text output unless an encoding is given."""
    e = dict(os.environ)
    e.update(env or {})
    kw.setdefault('text', True)
    return subprocess.run([PS, '-NoProfile', '-ExecutionPolicy', 'Bypass'] + args,
                          capture_output=True, env=e, stdin=subprocess.DEVNULL, timeout=120, **kw)


def driver(tmp, body, env=None, **kw):
    """Run body after dot-sourcing install.ps1 for its functions only (the main block does not run)."""
    f = tmp / 'drv.ps1'
    f.write_text(". '%s' -TestOnly\n" % SCRIPT + body, encoding='ascii')
    return ps(['-File', str(f)], env, **kw)


def copy_script(tmp, stubs):
    """A copy of install.ps1 with stubs inserted before its main block: the original file is never changed."""
    src = SCRIPT.read_bytes()
    assert MARKER in src
    copy = tmp / 'run' / 'install.ps1'
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(src.replace(MARKER, stubs.encode('ascii') + b'\n' + MARKER))
    return copy
