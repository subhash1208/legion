# Legion bootstrap for native Windows (Windows PowerShell 5.1 or newer).
# Run:  powershell -ExecutionPolicy Bypass -File install.ps1 [-Yes] [-DryRun]
# It gets Git, mise, Node 24, Python 3.13 and Claude Code, then runs the Python installer.
# Downloads are saved to a temp file and that file is run. Nothing is piped into a shell.
param(
    [switch]$Yes,
    [switch]$DryRun,
    [string]$With = '',
    [string]$MarketplaceSource = '',
    [string]$Security = '',
    [switch]$TestOnly   # tests only: define the functions and stop
)

$ErrorActionPreference = 'Stop'
$ShimsDir = '%LOCALAPPDATA%\mise\shims'
$ClaudeDocs = 'https://code.claude.com/docs/en/setup'

function Test-Cmd([string]$Name) {
    # LEGION_FAKE_MISSING is for tests only: it replaces the real lookup.
    if ($env:LEGION_FAKE_MISSING -ne $null -and $env:LEGION_FAKE_MISSING -ne '') {
        return -not (($env:LEGION_FAKE_MISSING -split ',') -contains $Name)
    }
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}
function Test-Git { Test-Cmd 'git' }
function Test-Mise { Test-Cmd 'mise' }

# Returns "3.13.1" or $null. Rejects a non-zero exit and the Microsoft Store stub.
function Get-PythonVersion([string]$Exe = 'python') {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = (& $Exe --version 2>&1 | Out-String)
        $code = $LASTEXITCODE
    } catch {
        return $null
    } finally {
        $ErrorActionPreference = $old
    }
    if ($code -ne 0 -or $out -match 'Microsoft Store') { return $null }
    if ($out -match 'Python (\d+\.\d+\.\d+)') { return $Matches[1] }
    return $null
}
function Test-Python([string]$Exe = 'python') {
    return ($null -ne (Get-PythonVersion $Exe))
}
function Test-PythonFloor([string]$Exe) {
    $v = Get-PythonVersion $Exe
    if ($null -eq $v) { return $false }
    $p = $v.Split('.')
    return ([int]$p[0] -eq 3 -and [int]$p[1] -ge 10)
}

# Registry access lives in these two functions so tests can replace them.
function Get-RegPath([string]$Scope) {
    if ($Scope -eq 'Machine') {
        $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SYSTEM\CurrentControlSet\Control\Session Manager\Environment')
    } else {
        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment')
    }
    if ($null -eq $key) { return '' }
    try {
        $v = $key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
    } finally { $key.Close() }
    return [string]$v
}
function Set-UserRegPath([string]$Value) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
    try {
        $key.SetValue('Path', $Value, [Microsoft.Win32.RegistryValueKind]::ExpandString)
    } finally { $key.Close() }
}

# Adds $Dir to the user Path once. Returns $true when it changed something.
function Add-UserPath([string]$Dir) {
    $current = Get-RegPath 'User'
    $want = [Environment]::ExpandEnvironmentVariables($Dir).TrimEnd('\').ToLowerInvariant()
    foreach ($e in ($current -split ';')) {
        if ($e -eq '') { continue }
        if ([Environment]::ExpandEnvironmentVariables($e).TrimEnd('\').ToLowerInvariant() -eq $want) { return $false }
    }
    if ($DryRun) { Write-Host "Would add $Dir to your user Path."; return $false }
    if ($current -eq '' -or $current.EndsWith(';')) { $new = $current + $Dir } else { $new = $current + ';' + $Dir }
    Set-UserRegPath $new
    return $true
}

# Rebuilds this session's Path from the Machine and User values.
function Update-SessionPath {
    $m = [Environment]::ExpandEnvironmentVariables((Get-RegPath 'Machine'))
    $u = [Environment]::ExpandEnvironmentVariables((Get-RegPath 'User'))
    $env:Path = ($m.TrimEnd(';') + ';' + $u.TrimEnd(';'))
}

# Starts a new process that sees only the Machine+User Path, and asks it for python.
function Test-HookPython {
    $m = [Environment]::ExpandEnvironmentVariables((Get-RegPath 'Machine'))
    $u = [Environment]::ExpandEnvironmentVariables((Get-RegPath 'User'))
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $(if ($env:ComSpec) { $env:ComSpec } else { 'cmd.exe' })
    $psi.Arguments = '/c python --version'
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.EnvironmentVariables['Path'] = ($m.TrimEnd(';') + ';' + $u.TrimEnd(';'))
    $proc = [System.Diagnostics.Process]::Start($psi)
    $out = $proc.StandardOutput.ReadToEnd() + $proc.StandardError.ReadToEnd()
    $proc.WaitForExit()
    # Same floor as hooks/run.sh (3.10+): the system Path comes first, so an older-but-fine Python there is OK.
    if ($proc.ExitCode -eq 0 -and $out -notmatch 'Microsoft Store' -and $out -match 'Python 3\.(\d+)\.' -and [int]$Matches[1] -ge 10) { return $true }
    $found = $(if ($proc.ExitCode -eq 0 -and $out.Trim()) { $out.Trim() } else { 'no Python' })
    Write-Host "Problem: a fresh terminal finds $found, and Legion hooks need Python 3.10 or newer."
    Write-Host '  Why: Windows searches the system Path before your own, so a Python installed for all users comes first.'
    Write-Host "  Fix: make sure $ShimsDir is in your user Path, and remove or upgrade any older Python on the system Path. Then open a new terminal and run this again."
    return $false
}

# Legion's hooks run through Git's sh.
function Test-HookSh {
    if (Test-Cmd 'sh') { return $true }
    foreach ($d in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, "$env:LOCALAPPDATA\Programs")) {
        if ($d -and (Test-Path (Join-Path $d 'Git\usr\bin\sh.exe'))) { return $true }
        if ($d -and (Test-Path (Join-Path $d 'Git\bin\sh.exe'))) { return $true }
    }
    Write-Host 'Problem: Git for Windows (which provides sh) was not found, and Legion hooks need it.'
    Write-Host '  Fix: install Git from https://git-scm.com/download/win and run this again.'
    return $false
}

function Install-WithWinget([string]$Why, [string[]]$WingetArgs) {
    $shown = 'winget ' + ($WingetArgs -join ' ')
    Write-Host "I need this because $Why"
    if ($DryRun) { Write-Host "Would run: $shown"; return }
    Write-Host "Running: $shown"
    & winget @WingetArgs --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "winget failed ($shown). Install it by hand and run this again." }
}

# Claude Code's installer puts claude.exe in %USERPROFILE%\.local\bin: make sure new terminals and this one find it.
function Add-ClaudePath {
    $dir = '%USERPROFILE%\.local\bin'
    if (-not (Test-Path (Join-Path ([Environment]::ExpandEnvironmentVariables($dir)) 'claude.exe'))) { return }
    Add-UserPath $dir | Out-Null
    Update-SessionPath
}

# Official installer: download to a temp file, run that file; fall back to npm.
function Save-Download([string]$Url, [string]$Path) {
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Path
}
function Install-ClaudeCode {
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('claude-install-' + [guid]::NewGuid().ToString('N') + '.ps1')
    Write-Host 'I need Claude Code because Legion is a plugin for it.'
    if ($DryRun) {
        Write-Host "Would run: Invoke-WebRequest https://claude.ai/install.ps1 -OutFile $tmp"
        Write-Host "Would run: powershell -ExecutionPolicy Bypass -File $tmp"
        Write-Host 'If that fails: npm install -g @anthropic-ai/claude-code'
        return $true
    }
    try {
        Save-Download 'https://claude.ai/install.ps1' $tmp
        & powershell -NoProfile -ExecutionPolicy Bypass -File $tmp
        if ($LASTEXITCODE -ne 0) { throw 'the Claude Code installer failed' }
        return $true
    } catch {
        Write-Host "The official Claude Code installer did not work ($($_.Exception.Message))."
    } finally {
        if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
    }
    if (Test-Cmd 'npm') {
        Write-Host 'Trying npm instead: npm install -g @anthropic-ai/claude-code'
        & npm install -g '@anthropic-ai/claude-code'
        if ($LASTEXITCODE -eq 0) { return $true }
    }
    Write-Host "Problem: Claude Code could not be installed. Follow $ClaudeDocs and run this again."
    return $false
}

function Get-Python {
    if (Test-Cmd 'mise') {
        $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        try { $p = (& mise which python 2>$null | Out-String).Trim() } catch { $p = '' } finally { $ErrorActionPreference = $old }
        if ($p -and (Test-PythonFloor $p)) { return $p }
    }
    if (Test-PythonFloor 'python') { return 'python' }
    return $null
}

if ($TestOnly) { return }

try {
    $passthrough = @()
    if ($Yes) { $passthrough += '--yes' }
    if ($DryRun) { $passthrough += '--dry-run' }
    if ($With) { $passthrough += @('--with', $With) }
    if ($MarketplaceSource) { $passthrough += @('--marketplace-source', $MarketplaceSource) }
    if ($Security) { $passthrough += @('--security', $Security) }

    $needGit = -not (Test-Git)
    $needMise = -not (Test-Mise)
    $needClaude = -not (Test-Cmd 'claude')

    if (($needGit -or $needMise) -and -not (Test-Cmd 'winget')) {
        Write-Host 'I need winget (Windows Package Manager) to install Git and mise, and it was not found.'
        Write-Host '  Git:  https://git-scm.com/download/win'
        Write-Host '  mise: https://mise.jdx.dev/installing-mise.html'
        Write-Host '  Install them, then run this again.'
        exit 1
    }

    if (($needGit -or $needMise -or $needClaude) -and -not $Yes -and -not $DryRun) {
        $args0 = [Environment]::GetCommandLineArgs() -join ' '
        if ($args0 -match '(?i)-NonInteractive' -or [Console]::IsInputRedirected) {
            Write-Host 'Some tools are missing and I cannot ask you here. Nothing was installed.'
            Write-Host 'Run again in a terminal, or add -Yes:  powershell -ExecutionPolicy Bypass -File install.ps1 -Yes'
            exit 1
        }
        $ans = Read-Host 'Some tools are missing and will be installed. Install them now? [y/N]'
        if ($ans -notmatch '^(?i)y') { Write-Host 'Nothing was installed.'; exit 1 }
    }

    if ($needGit) { Install-WithWinget 'Legion and Claude Code use Git, and their hooks use its sh.' @('install', '--id', 'Git.Git') }
    if ($needMise) { Install-WithWinget 'mise installs Node 24 and Python 3.13 for you.' @('install', 'jdx.mise') }
    if (-not $DryRun) { Update-SessionPath }

    Write-Host 'I need Node 24 and Python 3.13 because Legion tools and hooks use them.'
    if ($DryRun) {
        Write-Host 'Would run: mise use -g node@24 python@3.13'
    } else {
        & mise use -g node@24 python@3.13
        if ($LASTEXITCODE -ne 0) { throw 'mise could not install Node and Python. Fix the message above and run this again.' }
    }

    Write-Host "I need $ShimsDir on your user Path because hooks run without your profile."
    if (Add-UserPath $ShimsDir) { Write-Host 'Done.' } elseif (-not $DryRun) { Write-Host 'Already done, nothing changed.' }
    if (-not $DryRun) { Update-SessionPath }

    if (-not $DryRun) {
        if (-not (Test-HookPython)) { exit 1 }
        if (-not (Test-HookSh)) { exit 1 }
    } else {
        Write-Host 'Would check that a fresh terminal finds Python 3.13 and that Git sh exists.'
    }

    if ($needClaude) {
        if (-not (Install-ClaudeCode)) { exit 1 }
    }
    if (-not $DryRun) { Add-ClaudePath }

    if ($DryRun) {
        Write-Host ('Would run: python -m installer ' + ($passthrough -join ' '))
        exit 0
    }
    $py = Get-Python
    if (-not $py) { throw 'No Python 3.10 or newer was found. Open a new terminal and run this again.' }
    Write-Host 'Note: after this finishes, open a NEW terminal window so Claude Code and the new Path are picked up.'
    Set-Location $PSScriptRoot
    & $py -m installer @passthrough
    exit $LASTEXITCODE
} catch {
    Write-Host "Problem: $($_.Exception.Message)"
    exit 1
}
