# Solis bootstrap for native Windows (Windows PowerShell 5.1 or newer).
# Run:  powershell -ExecutionPolicy Bypass -File install.ps1 [-Yes] [-DryRun]
# It gets Git, mise, Node 26, Python 3.14 and Claude Code, then runs the Python installer.
# Downloads are saved to a temp file and that file is run. Nothing is piped into a shell.
param(
    [switch]$Yes,
    [switch]$DryRun,
    [string]$With = '',
    [string]$MarketplaceSource = '',
    [string]$Security = '',
    [switch]$AutoUpdate,
    [switch]$TestOnly   # tests only: define the functions and stop
)

$ErrorActionPreference = 'Stop'
$ShimsDir = '%LOCALAPPDATA%\mise\shims'
$ClaudeBin = '%USERPROFILE%\.local\bin'
$ClaudeDocs = 'https://code.claude.com/docs/en/setup'
$GitPage = 'https://git-scm.com/download/win'
$MisePage = 'https://mise.jdx.dev/installing-mise.html'

function Test-Cmd([string]$Name) {
    # SOLIS_FAKE_MISSING is for tests only: it replaces the real lookup.
    if ($env:SOLIS_FAKE_MISSING) {
        return -not (($env:SOLIS_FAKE_MISSING -split ',') -contains $Name)
    }
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}
function Test-Git { Test-Cmd 'git' }
function Test-Mise { Test-Cmd 'mise' }

# Returns "3.14.0" or $null. Rejects a non-zero exit and the Microsoft Store stub.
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
    return ([int]$p[0] -eq 3 -and [int]$p[1] -ge 9)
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
    # A direct registry write tells nobody, so new terminals would keep the old Path. Clearing a variable that does
    # not exist changes nothing, but .NET then tells Windows that the environment changed. ($null would arrive as ''
    # and set the variable on newer PowerShell.)
    [Environment]::SetEnvironmentVariable('SOLIS_PATH_CHANGED', [NullString]::Value, 'User')
}

# True when the python.exe in a folder is a real Python; the Microsoft Store stub, or a missing file, is not.
function Test-StorePython([string]$Dir) { return (Test-Python ($Dir + '\python.exe')) }

# A Path entry as a plain folder: variables filled in, no spaces, quotes or \ around it.
function Get-EntryDir([string]$Entry) {
    return [Environment]::ExpandEnvironmentVariables($Entry).Trim().Trim('"').TrimEnd('\')
}

# Index of the Microsoft Store folder in the user Path when its python is not real and no later entry
# holds a python or node, else -1. A Python or Node already on a later entry must keep coming first.
function Get-StoreStub([string]$Path) {
    $entries = @($Path -split ';')
    for ($i = 0; $i -lt $entries.Count; $i++) {
        $dir = Get-EntryDir $entries[$i]
        if ($dir -notlike '*\Microsoft\WindowsApps' -or (Test-StorePython $dir)) { continue }
        for ($j = $i + 1; $j -lt $entries.Count; $j++) {
            $later = Get-EntryDir $entries[$j]
            if ($later -eq '') { continue }
            foreach ($tool in @('python.exe', 'python.bat', 'python.cmd', 'node.exe', 'node.cmd')) {
                # File.Exists, not Test-Path with Join-Path: an entry on an unplugged drive must not stop the install
                if ([IO.File]::Exists($later + '\' + $tool)) { return -1 }
            }
        }
        return $i
    }
    return -1
}

# Adds $Dir to the user Path once. Returns $true when it changed something.
# -Before puts it right ahead of a Store folder whose python is not real, so mise's python wins there.
function Add-UserPath([string]$Dir, [switch]$Before) {
    $current = Get-RegPath 'User'
    $want = [Environment]::ExpandEnvironmentVariables($Dir).TrimEnd('\').ToLowerInvariant()
    foreach ($e in ($current -split ';')) {
        if ($e -eq '') { continue }
        if ([Environment]::ExpandEnvironmentVariables($e).TrimEnd('\').ToLowerInvariant() -eq $want) { return $false }
    }
    if ($DryRun) { Write-Host "Would add $Dir to your user Path."; return $false }
    $at = -1
    if ($Before) { $at = Get-StoreStub $current }
    if ($at -ge 0) {
        $entries = [System.Collections.ArrayList]@($current -split ';')
        $entries.Insert($at, $Dir)
        $new = $entries -join ';'
    } elseif ($current -eq '' -or $current.EndsWith(';')) { $new = $current + $Dir } else { $new = $current + ';' + $Dir }
    Set-UserRegPath $new
    return $true
}

# Rebuilds this session's Path from the Machine and User values.
function Update-SessionPath {
    $m = [Environment]::ExpandEnvironmentVariables((Get-RegPath 'Machine'))
    $u = [Environment]::ExpandEnvironmentVariables((Get-RegPath 'User'))
    $env:Path = ($m.TrimEnd(';') + ';' + $u.TrimEnd(';'))
}

# Solis's hooks run through Git's sh.
function Test-HookSh {
    if (Test-Cmd 'sh') { return $true }
    # Git may live in any folder (D:\Git): look next to git.exe (cmd\ or mingw64\bin\) first.
    $git = Get-Command git -ErrorAction SilentlyContinue
    if ($git -and $git.Source) {
        $gitDir = Split-Path $git.Source -Parent
        foreach ($root in @((Split-Path $gitDir -Parent), (Split-Path (Split-Path $gitDir -Parent) -Parent))) {
            if ($root -and ((Test-Path (Join-Path $root 'bin\sh.exe')) -or (Test-Path (Join-Path $root 'usr\bin\sh.exe')))) { return $true }
        }
    }
    foreach ($d in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, "$env:LOCALAPPDATA\Programs")) {
        if ($d -and (Test-Path (Join-Path $d 'Git\usr\bin\sh.exe'))) { return $true }
        if ($d -and (Test-Path (Join-Path $d 'Git\bin\sh.exe'))) { return $true }
    }
    Write-Host "Problem: Git for Windows was not found, and Solis's safety checks need it."
    Write-Host "  Fix: install Git from $GitPage and run this again."
    return $false
}

function Install-WithWinget([string]$Why, [string]$Name, [string]$Link, [string[]]$WingetArgs) {
    $shown = 'winget ' + ($WingetArgs -join ' ')
    Write-Host $Why
    if ($DryRun) { Write-Host "Would run: $shown"; return }
    Write-Host "Running: $shown"
    & winget @WingetArgs --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "winget could not install $Name (its message is above). If you chose No when Windows asked, run this again and choose Yes. Or install $Name yourself from $Link, then run this again." }
}

# Claude Code's installer puts claude.exe in %USERPROFILE%\.local\bin: make sure new terminals and this one find it.
function Add-ClaudePath {
    if (-not (Test-Path (Join-Path ([Environment]::ExpandEnvironmentVariables($ClaudeBin)) 'claude.exe'))) { return $false }
    $added = Add-UserPath $ClaudeBin
    Update-SessionPath
    return $added
}

# Official installer: download to a temp file, run that file; fall back to npm.
function Save-Download([string]$Url, [string]$Path) {
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Path
}
# The installer's text is UTF-8: returns the console encoding to restore, or $null when there is no console.
function Use-Utf8Console {
    try {
        $old = [Console]::OutputEncoding
        [Console]::OutputEncoding = [Text.Encoding]::UTF8
        return $old
    } catch { return $null }
}
function Install-ClaudeCode {
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('claude-install-' + [guid]::NewGuid().ToString('N') + '.ps1')
    Write-Host 'I need Claude Code because Solis is a plugin for it.'
    Write-Host 'Downloading and installing Claude Code. This can take a few minutes, and nothing may show until it is done.'
    if ($DryRun) {
        Write-Host "Would run: Invoke-WebRequest https://claude.ai/install.ps1 -OutFile $tmp"
        Write-Host "Would run: powershell -ExecutionPolicy Bypass -File $tmp"
        Write-Host 'If that fails: npm install -g @anthropic-ai/claude-code'
        return $true
    }
    $enc = Use-Utf8Console
    try {
        Save-Download 'https://claude.ai/install.ps1' $tmp
        & powershell -NoProfile -ExecutionPolicy Bypass -File $tmp | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'the Claude Code installer failed' }
        Write-Host 'If the text above asks you to change your Path yourself, skip that: Solis does it for you.'
        $script:ClaudeHow = 'script'
        return $true
    } catch {
        Write-Host "The official Claude Code installer did not work ($($_.Exception.Message))."
    } finally {
        if ($enc) { [Console]::OutputEncoding = $enc }
        if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
    }
    if (Test-Cmd 'npm') {
        Write-Host 'Trying npm instead: npm install -g @anthropic-ai/claude-code'
        & npm install -g '@anthropic-ai/claude-code' | Out-Host
        if ($LASTEXITCODE -eq 0) { $script:ClaudeHow = 'npm'; return $true }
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

# True when mise already gives Node 26 and Python 3.14 outside any project folder.
function Test-MiseTools {
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try {
        $n = (& mise -C $HOME current node 2>$null | Out-String).Trim()
        $p = (& mise -C $HOME current python 2>$null | Out-String).Trim()
    } catch { return $false } finally { $ErrorActionPreference = $old }
    return ($n.StartsWith('26.') -and $p.StartsWith('3.14.'))
}

if ($TestOnly) { return }

try {
    $passthrough = @()
    if ($Yes) { $passthrough += '--yes' }
    if ($DryRun) { $passthrough += '--dry-run' }
    if ($With) { $passthrough += @('--with', $With) }
    if ($MarketplaceSource) { $passthrough += @('--marketplace-source', $MarketplaceSource) }
    if ($Security) { $passthrough += @('--security', $Security) }
    if ($AutoUpdate) { $passthrough += '--auto-update' }

    $needGit = -not (Test-Git)
    $needMise = -not (Test-Mise)
    $needClaude = -not (Test-Cmd 'claude')
    $changed = $needGit -or $needMise -or $needClaude
    $tools = $false
    $installed = @()   # NAME=HOW pairs for the Python installer's record
    $pathAdded = @()

    $count = [int]$needGit + [int]$needMise + [int]$needClaude
    $pronoun = 'it'
    if ($count -gt 1) { $pronoun = 'them' }
    if ($changed) {
        if ($count -gt 1) { Write-Host 'Solis needs these programs, and this computer does not have them:' }
        else { Write-Host 'Solis needs this program, and this computer does not have it:' }
        if ($needGit) { Write-Host '  - Git' }
        if ($needMise) { Write-Host '  - mise, a small tool that installs Node 26 and Python 3.14' }
        if ($needClaude) { Write-Host '  - Claude Code' }
    }

    if (($needGit -or $needMise) -and -not (Test-Cmd 'winget')) {
        $what = @(); $links = @(); $wpron = 'it'
        if ($needGit) { $what += 'Git'; $links += "  Git:  $GitPage" }
        if ($needMise) { $what += 'mise'; $links += "  mise: $MisePage" }
        if ($needGit -and $needMise) { $wpron = 'them' }
        Write-Host "I need winget (Windows Package Manager) to install $($what -join ' and '), and it was not found."
        foreach ($l in $links) { Write-Host $l }
        Write-Host "  Install $wpron, then run this again."
        exit 1
    }

    if ($needGit -or $needMise) {
        $wg = @(); $ids = @(); $allow = @()
        if ($needGit) { $wg += 'Git'; $ids += 'winget show Git.Git'; $allow += 'for Git' }
        if ($needMise) { $wg += 'mise'; $ids += 'winget show jdx.mise'; $allow += 'for Microsoft Visual C++ (mise needs it)' }
        $through = 'comes through'; $terms = 'its licence terms'; $about = 'it'
        if ($wg.Count -gt 1) { $through = 'come through'; $terms = 'their licence terms'; $about = 'them' }
        Write-Host ("$($wg -join ' and ') $through winget, Microsoft's own installer. Installing $about accepts $terms and winget's terms.")
        Write-Host ("To read about $about first: " + ($ids -join ', '))
        Write-Host ('Windows may ask you to allow changes, ' + ($allow -join ' and ') + '. Choose Yes.')
    }

    if ($changed -and -not $Yes -and -not $DryRun) {
        $args0 = [Environment]::GetCommandLineArgs() -join ' '
        if ($args0 -match '(?i)-NonInteractive' -or [Console]::IsInputRedirected) {
            Write-Host 'Some tools are missing and I cannot ask you here. Nothing was installed.'
            Write-Host 'Run again in a terminal, or add -Yes:  powershell -ExecutionPolicy Bypass -File install.ps1 -Yes'
            exit 1
        }
        $ans = Read-Host "Install $pronoun now? [y/N]"
        if ($ans -notmatch '^(?i)y') { Write-Host 'Nothing was installed.'; exit 1 }
    }

    Write-Host 'Getting ready'
    Write-Host "  Solis needs Node 26 and Python 3.14. A small tool called mise installs them, and its folder goes on your Path so Solis's safety checks can find them."
    if ($needGit) { Install-WithWinget 'Solis and Claude Code use Git to get plugins and to run safety checks.' 'Git' $GitPage @('install', '--id', 'Git.Git'); $installed += 'git=winget' }
    if ($needMise) { Install-WithWinget 'mise installs Node 26 and Python 3.14 for you.' 'mise' $MisePage @('install', 'jdx.mise'); $installed += 'mise=winget' }
    if (-not $DryRun) { Update-SessionPath }

    if (-not (Test-MiseTools)) {
        if ($DryRun) {
            Write-Host 'Would run: mise use -g node@26 python@3.14'
        } else {
            Write-Host 'Installing Node 26 and Python 3.14 with mise...'
            & mise use -g node@26 python@3.14
            if ($LASTEXITCODE -ne 0) { throw 'mise could not install Node and Python. Fix the message above and run this again.' }
            $tools = $true
            $installed += 'mise_tools=yes'
        }
    }

    $shimAdded = Add-UserPath $ShimsDir -Before
    if ($shimAdded) { $pathAdded += $ShimsDir }
    if (-not $DryRun) { Update-SessionPath }

    if (-not $DryRun) {
        if (-not (Test-HookSh)) { exit 1 }
    } else {
        Write-Host "Would check that Git for Windows is ready for Solis's safety checks."
    }

    if ($needClaude) {
        if (-not (Install-ClaudeCode)) { exit 1 }
        if ($script:ClaudeHow) { $installed += ('claude=' + $script:ClaudeHow) }
    }
    $claudeAdded = $false
    if (-not $DryRun) {
        $claudeAdded = Add-ClaudePath
        if ($claudeAdded) { $pathAdded += $ClaudeBin }
    }

    if (-not $DryRun) {
        if (-not ($changed -or $tools -or $shimAdded -or $claudeAdded)) {
            Write-Host 'Checked. Node 26 and Python 3.14 are ready, and the mise folder is on your Path.'
        } else {
            $parts = @()
            if ($changed) { $parts += 'Installed the missing tools.' }
            if ($tools) { $parts += 'Installed Node 26 and Python 3.14.' }
            if ($shimAdded) { $parts += 'Added the mise folder to your user Path.' }
            if ($claudeAdded) { $parts += "Added Claude Code's folder to your user Path." }
            Write-Host ('Done. ' + ($parts -join ' '))
        }
    }

    if ($DryRun) {
        Write-Host ('Would run: python -m installer ' + ($passthrough -join ' '))
        exit 0
    }
    $py = Get-Python
    if (-not $py) { throw 'No Python 3.9 or newer was found. Open a new terminal and run this again.' }
    if ($changed -or $tools -or $shimAdded -or $claudeAdded) {
        Write-Host 'Note: after this finishes, open a NEW terminal window so Claude Code and the new Path are picked up.'
    }
    $record = @()
    foreach ($x in $installed) { $record += '--installed'; $record += $x }
    foreach ($x in $pathAdded) { $record += '--path-added'; $record += $x }
    Set-Location $PSScriptRoot
    & $py -m installer @passthrough @record
    exit $LASTEXITCODE
} catch {
    Write-Host "Problem: $($_.Exception.Message)"
    exit 1
}
