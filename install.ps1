# livery installer for Windows 10/11. Run it in PowerShell from the livery folder:
#
#     powershell -ExecutionPolicy Bypass -File install.ps1            (add -Ffmpeg for videos)
#
# It gets Python if you don't have it (winget, or python.org when winget is missing),
# installs the board (textual), puts `livery` on your PATH, sets the hotkey listener to start
# at logon, and runs `livery setup` - a few questions about your monitors and wallpaper app.
# Nothing here needs admin rights. Re-running it is safe.

#     powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall  (keeps your packs; add
#                                                     -RemoveSettings to delete them too)

#     Extras it asks about (y/N), or installs straight away with a switch:
#     -Termwall   termwall, the live system-stats wallpaper (github.com/PantoYT/termwall)
#     -Vencord    Vencord, so Discord can follow the palette (vencord.dev)
#     -Spicetify  Spicetify, so Spotify can follow the palette (spicetify.app)

param(
    [switch]$Ffmpeg,          # also install ffmpeg (videos, baking scenes)
    [switch]$Termwall,        # install termwall without asking
    [switch]$Vencord,         # install Vencord without asking
    [switch]$Spicetify,       # install Spicetify without asking
    [switch]$Yes,             # answer yes to every extra
    [switch]$NoAutostart,     # don't start the listener at logon
    [switch]$Uninstall,       # undo everything this script did
    [switch]$RemoveSettings   # with -Uninstall: also delete packs.json and state (your packs)
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is 10x slower with the bar
function Say($m) { Write-Host "livery: $m" -ForegroundColor Cyan }
function Warn($m) { Write-Host "livery: $m" -ForegroundColor Yellow }

function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'Machine')
}

function Add-UserPath($dir) {
    $cur = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not $cur) { $cur = '' }
    if (($cur -split ';') -notcontains $dir) {
        [Environment]::SetEnvironmentVariable('Path', ($cur.TrimEnd(';') + ';' + $dir).TrimStart(';'), 'User')
    }
    Refresh-Path
}

function Find-Python {
    # "python" can be the Microsoft Store stub that only opens the Store - check it really runs
    foreach ($c in 'py', 'python', 'python3') {
        if (Get-Command $c -ErrorAction SilentlyContinue) {
            try {
                $v = & $c -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
                if ($LASTEXITCODE -eq 0 -and $v -and ([version]$v -ge [version]'3.12')) { return $c }
            } catch { }
        }
    }
    return $null
}

function Install-Python {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Say 'installing Python with winget...'
        winget install --id Python.Python.3.13 -e --scope user --silent --accept-package-agreements --accept-source-agreements
    } else {
        Say 'no winget here - getting Python from python.org...'
        $list = (Invoke-WebRequest 'https://www.python.org/ftp/python/' -UseBasicParsing).Content
        $vers = [regex]::Matches($list, 'href="(3\.1[3-9]\.\d+)/"') | ForEach-Object { [version]$_.Groups[1].Value } |
                Sort-Object -Descending
        $url = $null
        foreach ($v in $vers) {
            $try = "https://www.python.org/ftp/python/$v/python-$v-amd64.exe"
            try { Invoke-WebRequest $try -Method Head -UseBasicParsing | Out-Null; $url = $try; break } catch { }
        }
        if (-not $url) { throw 'could not find a Python installer on python.org - install Python 3.12+ yourself and run this again' }
        $exe = Join-Path $env:TEMP (Split-Path $url -Leaf)
        Invoke-WebRequest $url -OutFile $exe -UseBasicParsing
        Say "running $(Split-Path $url -Leaf) (no admin, adds Python to PATH)..."
        Start-Process $exe -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_launcher=1' -Wait
    }
    Refresh-Path
}

function Install-Ffmpeg {
    if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { Say 'ffmpeg: already there'; return }
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Say 'installing ffmpeg with winget...'
        winget install --id Gyan.FFmpeg -e --silent --accept-package-agreements --accept-source-agreements
        Refresh-Path
        return
    }
    Say 'no winget - getting a ready-made ffmpeg build (gyan.dev)...'
    $zip = Join-Path $env:TEMP 'ffmpeg-release-essentials.zip'
    Invoke-WebRequest 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip -UseBasicParsing
    $dest = Join-Path $env:LOCALAPPDATA 'Programs\ffmpeg'
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    Expand-Archive $zip -DestinationPath $dest
    $bin = Get-ChildItem $dest -Recurse -Filter ffmpeg.exe | Select-Object -First 1
    Add-UserPath $bin.DirectoryName
    Say "ffmpeg: $($bin.FullName)"
}

function Ask($question, [bool]$forced) {
    # y/N: Enter = no. A switch (or -Yes) answers for you; without a console the answer is no.
    if ($forced -or $Yes) { return $true }
    if (-not [Environment]::UserInteractive -or [Console]::IsInputRedirected) { return $false }
    $a = Read-Host "livery: $question [y/N]"
    return ($a -match '^\s*(y|yes|t|tak)\s*$')
}

function Register-Logon($name, $exe, $arguments, $dir) {
    $me = "$env:USERDOMAIN\$env:USERNAME"
    $act = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $dir
    $trg = New-ScheduledTaskTrigger -AtLogOn -User $me
    $set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    $prn = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $name -Action $act -Trigger $trg -Settings $set -Principal $prn -Force | Out-Null
    Start-ScheduledTask -TaskName $name
}

function Install-Termwall($py, $code) {
    $dest = (& $py (Join-Path $code 'livery.py') termwall --suggest).Trim()
    if (Test-Path (Join-Path $dest 'termwall_api.py')) {
        Say "termwall: already in $dest"
    } else {
        Say "termwall: downloading to $dest ..."
        $zip = Join-Path $env:TEMP 'termwall-main.zip'
        Invoke-WebRequest 'https://github.com/PantoYT/termwall/archive/refs/heads/main.zip' -OutFile $zip -UseBasicParsing
        $tmp = Join-Path $env:TEMP 'termwall-main'
        if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
        Expand-Archive $zip -DestinationPath $tmp
        New-Item -ItemType Directory -Force $dest | Out-Null
        Copy-Item (Join-Path $tmp 'termwall-main\*') $dest -Recurse -Force
    }
    & $py -m pip install --user --upgrade --quiet --disable-pip-version-check psutil
    if ($LASTEXITCODE -ne 0) { Warn 'pip could not install psutil - termwall will show no stats'; return }
    $pyw = & $py -c "import os, sys; print(os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'))"
    Register-Logon 'termwall api' $pyw ('"' + (Join-Path $dest 'termwall_api.py') + '"') $dest
    Say 'termwall: its stats server starts at logon, running now'
    & $py (Join-Path $code 'livery.py') termwall $dest --side
}

function Install-Vencord {
    $exe = Join-Path $env:TEMP 'VencordInstallerCli.exe'
    Say 'Vencord: downloading the official installer (github.com/Vencord/Installer)...'
    Invoke-WebRequest 'https://github.com/Vencord/Installer/releases/latest/download/VencordInstallerCli.exe' -OutFile $exe -UseBasicParsing
    Say 'Vencord: installing into Discord (Discord restarts)...'
    & $exe --install --branch auto
    if ($LASTEXITCODE -ne 0) { Warn 'the Vencord installer reported an error - run it by hand from vencord.dev'; return $false }
    return $true
}

function Install-Spicetify {
    if (Get-Command spicetify -ErrorAction SilentlyContinue) { Say 'Spicetify: already there'; return $true }
    if (Test-Path (Join-Path $env:LOCALAPPDATA 'spicetify\spicetify.exe')) { Say 'Spicetify: already there'; return $true }
    Say 'Spicetify: running its official installer (spicetify.app). It asks about its Marketplace - your choice.'
    Say 'Spicetify works with Spotify from spotify.com, not the Microsoft Store version.'
    Invoke-Expression (Invoke-WebRequest 'https://raw.githubusercontent.com/spicetify/cli/main/install.ps1' -UseBasicParsing).Content
    Refresh-Path
    return [bool]((Get-Command spicetify -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $env:LOCALAPPDATA 'spicetify\spicetify.exe')))
}

# --- uninstall ---------------------------------------------------------------------------------
if ($Uninstall) {
    $code = $PSScriptRoot
    if (-not $code -or -not (Test-Path (Join-Path $code 'livery.py'))) { $code = Join-Path $env:LOCALAPPDATA 'Programs\livery' }
    $py = Find-Python
    if ($py -and (Test-Path (Join-Path $code 'livery.py'))) {
        Say 'giving the apps their own colors back...'
        & $py (Join-Path $code 'livery.py') apps off all
        $home_ = & $py -c "import sys; sys.path.insert(0, r'$code'); from liverylib.config import HOME; print(HOME)"
    }
    if (Get-ScheduledTask -TaskName 'livery listener' -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName 'livery listener' -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName 'livery listener' -Confirm:$false
        Say 'autostart removed'
    }
    if (Get-ScheduledTask -TaskName 'termwall api' -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName 'termwall api' -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName 'termwall api' -Confirm:$false
        Say 'termwall autostart removed (its folder stays)'
    }
    Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
        Where-Object { $_.CommandLine -match 'livery\.py' -and $_.CommandLine -match 'listen' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Say 'listener stopped'
    $cur = [Environment]::GetEnvironmentVariable('Path', 'User')
    if ($cur) {
        $kept = ($cur -split ';' | Where-Object { $_ -and ($_.TrimEnd('\') -ne $code.TrimEnd('\')) }) -join ';'
        [Environment]::SetEnvironmentVariable('Path', $kept, 'User')
        Say '`livery` removed from PATH'
    }
    if ($RemoveSettings -and $home_ -and (Test-Path (Join-Path $home_ 'packs.json'))) {
        Remove-Item $home_ -Recurse -Force
        Say "settings deleted: $home_"
    } elseif ($home_) {
        Say "your packs stay in $home_ (-RemoveSettings deletes them)"
    }
    Say "done. The livery folder itself ($code) can be deleted now; Python and ffmpeg stay installed."
    return
}

# --- the code: this folder, or a fresh download next to your other programs -----------------
$code = $PSScriptRoot
if (-not $code -or -not (Test-Path (Join-Path $code 'livery.py'))) {
    $code = Join-Path $env:LOCALAPPDATA 'Programs\livery'
    Say "downloading livery to $code ..."
    $zip = Join-Path $env:TEMP 'livery-main.zip'
    Invoke-WebRequest 'https://github.com/PantoYT/livery/archive/refs/heads/main.zip' -OutFile $zip -UseBasicParsing
    $tmp = Join-Path $env:TEMP 'livery-main'
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    Expand-Archive $zip -DestinationPath $tmp
    New-Item -ItemType Directory -Force $code | Out-Null
    Copy-Item (Join-Path $tmp 'livery-main\*') $code -Recurse -Force
}
Say "code: $code"

# --- Python ----------------------------------------------------------------------------------
$py = Find-Python
if (-not $py) { Install-Python; $py = Find-Python }
if (-not $py) { throw 'Python still not found - open a new PowerShell window and run this again' }
Say "python: $(& $py -c 'import sys; print(sys.executable)')"

Say 'installing the board (textual)...'
& $py -m pip install --user --upgrade --quiet --disable-pip-version-check textual
if ($LASTEXITCODE -ne 0) { Warn 'pip could not install textual - the board will not open, everything else works' }

if ($Ffmpeg) { Install-Ffmpeg }

# --- an older livery somewhere else: this folder takes over (an update keeps every pack) -----
$cur = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($cur) {
    $old = $cur -split ';' | Where-Object { $_ -and ($_.TrimEnd('\') -ne $code.TrimEnd('\')) -and (Test-Path (Join-Path $_ 'livery.py')) }
    if ($old) {
        [Environment]::SetEnvironmentVariable('Path', (($cur -split ';' | Where-Object { $_ -and ($old -notcontains $_) }) -join ';'), 'User')
        Say "older livery left PATH: $($old -join ', ') (that folder can be deleted; your packs are elsewhere)"
    }
}
Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -match 'livery\.py' -and $_.CommandLine -match 'listen' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# --- `livery` on PATH ------------------------------------------------------------------------
Add-UserPath $code
Say 'the `livery` command works in new terminal windows'

# --- settings: the questions on a first install; an update keeps them unless you want them again
$settings = (& $py -c "import sys; sys.path.insert(0, r'$code'); from liverylib.config import PACKS; print(PACKS)").Trim()
$version = (Get-Content (Join-Path $code 'VERSION') -ErrorAction SilentlyContinue | Select-Object -First 1)
if (Test-Path $settings) {
    Say "livery $version - updating; your packs stay ($settings)"
    if (Ask 'Ask the setup questions again (monitors, engine, hotkeys)?' $false) { & $py (Join-Path $code 'livery.py') setup }
} else {
    & $py (Join-Path $code 'livery.py') setup
}

# --- extras: each one is optional, Enter = no ------------------------------------------------
$lv = Join-Path $code 'livery.py'
Write-Host ''
if (Ask 'termwall - a live system-stats wallpaper for a second monitor, in the pack''s colors?' $Termwall) {
    try { Install-Termwall $py $code } catch { Warn "termwall: $_" }
}
if (Ask 'Vencord - Discord in the pack''s colors? (modifies your Discord install)' $Vencord) {
    try { if (Install-Vencord) { & $py $lv apps on discord } } catch { Warn "Vencord: $_" }
}
if (Ask 'Spicetify - Spotify in the pack''s colors? (modifies your Spotify install)' $Spicetify) {
    try { if (Install-Spicetify) { & $py $lv apps on spotify } } catch { Warn "Spicetify: $_" }
}

# --- start the listener at logon (a Task Scheduler task starts at once; the Startup folder can lag minutes)
if (-not $NoAutostart) {
    $pyw = & $py -c "import os, sys; print(os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'))"
    Register-Logon 'livery listener' $pyw ('"' + $lv + '" listen') $code
    Say 'listener: starts at logon, running now (hotkeys work)'
}

Say 'done. Open a NEW terminal and type: livery'
