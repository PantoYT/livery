# livery extras: termwall, Vencord, Spicetify, ffmpeg - each through its own official installer -
# and the experimental folder-icons (a git clone plus Pillow, Node.js and git through winget).
# install.ps1 dot-sources this file for its functions; the .exe installer runs it with switches:
#
#     powershell -ExecutionPolicy Bypass -File tools\extras.ps1 -DoTermwall -DoVencord -Python <python.exe>
#
# When livery is already set up (packs.json exists), it also switches the matching livery parts
# on (apps on discord/spotify, termwall on a side monitor); otherwise `livery setup` offers them.

param(
    [switch]$DoTermwall,
    [switch]$DoVencord,
    [switch]$DoSpicetify,
    [switch]$DoFfmpeg,
    [switch]$DoFolderIcons,    # experimental
    [string]$Python = ''       # the Python that runs livery (default: livery.cmd's choice)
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

function Start-Termwall($dest) {
    # A silent first install leaves termwall's server to the next logon (its installer starts it only
    # when somebody is watching), and until then the wallpaper has nothing to show.
    $exe = Join-Path $dest 'termwallw.exe'
    if (-not (Test-Path $exe) -or (Get-Process termwall, termwallw -ErrorAction SilentlyContinue)) { return }
    Start-Process $exe -WorkingDirectory $dest
    Say 'termwall: its stats server is running (from now on it starts at logon)'
}

function Install-Termwall {
    # termwall's own installer (3.0 on: one compiled program, no Python): the program, its stats server
    # at logon, Wallpaper Engine / Lively links. A 2.x install (termwall_api.py) is updated by it.
    $dest = Join-Path $env:LOCALAPPDATA 'Programs\termwall'
    if (Test-Path (Join-Path $dest 'termwall.exe')) {
        Say "termwall: already installed ($dest)"
        Start-Termwall $dest
        return $true
    }
    $viaWinget = $false
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget show --id PantoYT.termwall -e --accept-source-agreements *> $null
        if ($LASTEXITCODE -eq 0) {
            Say 'termwall: installing with winget...'
            # Out-Host: shown, and not mixed into what this function returns
            winget install --id PantoYT.termwall -e --silent --accept-package-agreements --accept-source-agreements | Out-Host
            $viaWinget = $true
        }
    }
    if (-not $viaWinget) {
        Say 'termwall: downloading its installer (github.com/PantoYT/termwall/releases)...'
        $rel = Invoke-RestMethod 'https://api.github.com/repos/PantoYT/termwall/releases/latest' -Headers @{ 'User-Agent' = 'livery' }
        $asset = $rel.assets | Where-Object { $_.name -like 'termwall-setup-*.exe' } | Select-Object -First 1
        if (-not $asset) { throw 'no termwall installer in the latest release' }
        $exe = Join-Path $env:TEMP $asset.name
        Invoke-WebRequest $asset.browser_download_url -OutFile $exe -UseBasicParsing
        # WaitForExit: Start-Process -Wait would also wait for the stats server it leaves running
        (Start-Process $exe -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -PassThru).WaitForExit()
    }
    if (-not (Test-Path (Join-Path $dest 'termwall.exe'))) { throw "termwall did not land in $dest" }
    Say "termwall: installed ($dest)"
    Start-Termwall $dest
    return $true
}

function Find-PipPython {
    # a regular Python with pip (livery's bundled embeddable one has none); same order as folder-icons.cmd
    foreach ($c in 'py', 'python', 'python3') {
        if (Get-Command $c -ErrorAction SilentlyContinue) {
            $pre = if ($c -eq 'py') { @('-3') } else { @() }
            try {
                & $c @pre -c "import sys, pip; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
                if ($LASTEXITCODE -eq 0) { return , (@($c) + $pre) }
            } catch { }
        }
    }
    return $null
}

function Install-WingetTool([string]$command, [string]$id) {
    if (Get-Command $command -ErrorAction SilentlyContinue) { return }
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "needs $command, and there is no winget to install it" }
    Say "folder-icons: installing $command with winget ($id)..."
    winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements
    Refresh-Path
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { throw "$command still not found after winget" }
}

function Install-FolderIcons {
    # EXPERIMENTAL. folder-icons (github.com/PantoYT/folder-icons) gives project folders VS Code
    # icon-theme icons; livery's folder_icons plugin recolors them per pack. It needs a regular
    # Python with Pillow, Node.js (renders the SVGs) and git (fetches the icon sets).
    $dest = if ($env:FOLDER_ICONS_HOME) { $env:FOLDER_ICONS_HOME } else { Join-Path $env:LOCALAPPDATA 'Programs\folder-icons' }
    Install-WingetTool 'git' 'Git.Git'
    Install-WingetTool 'node' 'OpenJS.NodeJS.LTS'
    $py = Find-PipPython
    if (-not $py) {
        Install-WingetTool 'py' 'Python.Python.3.13'
        $py = Find-PipPython
        if (-not $py) { throw 'no Python with pip found' }
    }
    $exe, $pre = $py[0], @($py | Select-Object -Skip 1)
    if (Test-Path (Join-Path $dest '.git')) {
        Say "folder-icons: updating $dest"
        git -C $dest pull --ff-only -q
    } elseif (Test-Path (Join-Path $dest 'folder_icons.py')) {
        Say "folder-icons: using the copy in $dest"
    } else {
        Say "folder-icons: cloning into $dest"
        git clone -q https://github.com/PantoYT/folder-icons $dest
    }
    if ($LASTEXITCODE -ne 0) { throw 'git failed' }
    Say 'folder-icons: Pillow, the SVG renderer and the icon sets...'
    & $exe @pre -m pip install --user --quiet --disable-pip-version-check pillow
    if ($LASTEXITCODE -ne 0) { throw 'pip could not install Pillow' }
    Push-Location $dest
    try {
        npm install --silent --no-fund --no-audit
        if ($LASTEXITCODE -ne 0) { throw 'npm install failed' }
        & $exe @pre folder_icons.py fetch
        if ($LASTEXITCODE -ne 0) { throw 'fetching the icon sets failed' }
        $out = & $exe @pre folder_icons.py selftest
        if ($LASTEXITCODE -ne 0) { throw "folder-icons selftest failed: $out" }
        Say "folder-icons: $out"
    } finally { Pop-Location }
    Add-UserPath $dest
    Say 'folder-icons: installed. Next, once: `folder-icons apply <your projects folder>`, then `livery apps on folder_icons`'
    return $true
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
    if ((Get-Command spicetify -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $env:LOCALAPPDATA 'spicetify\spicetify.exe'))) {
        Say 'Spicetify: already there'; return $true
    }
    Say 'Spicetify: running its official installer (spicetify.app). It asks about its Marketplace - your choice.'
    Say 'Spicetify works with Spotify from spotify.com, not the Microsoft Store version.'
    Invoke-Expression (Invoke-WebRequest 'https://raw.githubusercontent.com/spicetify/cli/main/install.ps1' -UseBasicParsing).Content
    Refresh-Path
    return [bool]((Get-Command spicetify -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $env:LOCALAPPDATA 'spicetify\spicetify.exe')))
}

function Invoke-Livery([string]$py, [string[]]$arguments) {
    $lv = Join-Path (Split-Path $PSScriptRoot -Parent) 'livery.py'
    if ($py) { & $py $lv @arguments } else { & (Join-Path (Split-Path $PSScriptRoot -Parent) 'livery.cmd') @arguments }
}

function Test-LiverySetUp([string]$py) {
    $code = Split-Path $PSScriptRoot -Parent
    $exe = if ($py) { $py } else { 'python' }
    $packs = (& $exe -c "import sys; sys.path.insert(0, r'$code'); from liverylib.config import PACKS; print(PACKS)").Trim()
    return (Test-Path $packs)
}

# --- run as a script with switches (the .exe installer) ---------------------------------------
if ($MyInvocation.InvocationName -ne '.') {
    $setUp = Test-LiverySetUp $Python
    if ($DoFfmpeg) { try { Install-Ffmpeg } catch { Warn "ffmpeg: $_" } }
    if ($DoTermwall) {
        try {
            if ((Install-Termwall) -and $setUp) {
                Invoke-Livery $Python @('termwall', (Join-Path $env:LOCALAPPDATA 'Programs\termwall'), '--side')
            }
        } catch { Warn "termwall: $_" }
    }
    if ($DoVencord) {
        try { if ((Install-Vencord) -and $setUp) { Invoke-Livery $Python @('apps', 'on', 'discord') } } catch { Warn "Vencord: $_" }
    }
    if ($DoSpicetify) {
        try { if ((Install-Spicetify) -and $setUp) { Invoke-Livery $Python @('apps', 'on', 'spotify') } } catch { Warn "Spicetify: $_" }
    }
    if ($DoFolderIcons) {
        # no `apps on` here: the plugin needs `folder-icons apply <root>` first, which only you can answer
        try { [void](Install-FolderIcons) } catch { Warn "folder-icons: $_" }
    }
}
