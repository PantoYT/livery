# Builds build\livery-setup-<version>.exe: livery's code + an embeddable Python with textual +
# livery-live.exe (live\, Rust), packed by Inno Setup. Runs locally (Rust, Python and Inno Setup
# installed) and in GitHub Actions.
#
#     powershell -ExecutionPolicy Bypass -File installer\build.ps1
#
# The version comes from VERSION. The code is what git tracks (git archive), so nothing local
# or private (packs.json, state/, build output) can end up in the installer. livery-live is built
# from that copy too. The MSVC toolchain links WebView2's loader into it; with the GNU toolchain
# WebView2Loader.dll is staged next to it.

param([string]$PythonVersion = '3.13.7')

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path $PSScriptRoot -Parent
$build = Join-Path $root 'build'
$stage = Join-Path $build 'stage'
$py = Join-Path $stage 'python'
$version = (Get-Content (Join-Path $root 'VERSION') | Select-Object -First 1).Trim()
Write-Host "livery $version, Python $PythonVersion"

if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force $stage | Out-Null

# 1. the code, exactly as committed
$zipCode = Join-Path $build 'code.zip'
git -C $root archive --format=zip -o $zipCode HEAD
if ($LASTEXITCODE -ne 0) { throw 'git archive failed' }
Expand-Archive $zipCode -DestinationPath $stage
Remove-Item $zipCode

# 2. livery-live, which draws a Wallpaper Engine scene in characters while it plays. Built in the
# staged copy (its .cargo\config.toml links the C runtime in), into a target folder kept between
# local builds; then only the program stays.
Push-Location (Join-Path $stage 'live')
try {
    cargo build --release --locked --target-dir (Join-Path $build 'live-target')
    if ($LASTEXITCODE -ne 0) { throw 'cargo build of livery-live failed' }
} finally { Pop-Location }
$release = Join-Path $build 'live-target\release'
Copy-Item (Join-Path $release 'livery-live.exe') $stage
if (rustc -vV | Select-String 'host: .*-gnu') {
    # webview2-com-sys unpacks it for arm64, x64 and x86: the first one found is ARM64's
    $loader = Get-ChildItem $release -Filter 'WebView2Loader.dll' -Recurse | Where-Object { $_.Directory.Name -eq 'x64' } |
        Select-Object -First 1
    if (-not $loader) { throw 'WebView2Loader.dll (x64) not found for the GNU build' }
    Copy-Item $loader.FullName $stage
}
# nothing it needs may be missing on a fresh Windows
python (Join-Path $root 'tools\check_imports.py') (Join-Path $stage 'livery-live.exe')
if ($LASTEXITCODE -ne 0) { throw 'livery-live needs a DLL that Windows does not have' }
& (Join-Path $stage 'livery-live.exe') --version
if ($LASTEXITCODE -ne 0) { throw 'livery-live --version failed' }

foreach ($dev in '.github', 'installer', 'live', 'tools\check_imports.py', '.gitattributes', '.gitignore',
                 'install.ps1', 'livery-listen.vbs') {
    $p = Join-Path $stage $dev
    if (Test-Path $p) { Remove-Item $p -Recurse -Force }
}

# 3. embeddable Python (python.org, signed by the PSF)
New-Item -ItemType Directory -Force $py | Out-Null
$zip = Join-Path $build "python-$PythonVersion-embed-amd64.zip"
if (-not (Test-Path $zip)) {
    Invoke-WebRequest "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" -OutFile $zip -UseBasicParsing
}
Expand-Archive $zip -DestinationPath $py
# the embeddable build ignores site-packages and the script's folder until its ._pth says so
$pth = Get-ChildItem $py -Filter 'python*._pth' | Select-Object -First 1
$tag = $pth.BaseName
Set-Content -Path $pth.FullName -Encoding ascii -Value @("$tag.zip", '.', 'Lib\site-packages', '..', 'import site')

# 4. textual (the board) for that Python - pure-Python wheels
$short = ($PythonVersion -split '\.')[0..1] -join '.'
python -m pip install textual --target (Join-Path $py 'Lib\site-packages') --only-binary=:all: `
    --platform win_amd64 --python-version $short --implementation cp --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw 'pip could not fetch textual' }

# 5. the bundled Python must really run livery
$env:LIVERY_HOME = Join-Path $build 'selftest-home'
& (Join-Path $py 'python.exe') (Join-Path $stage 'livery.py') selftest
$rc = $LASTEXITCODE
Remove-Item Env:LIVERY_HOME
if ($rc -ne 0) { throw 'livery selftest failed with the bundled Python' }
& (Join-Path $py 'python.exe') -c "import textual, livery_tui; print('board imports: textual', textual.__version__)"
if ($LASTEXITCODE -ne 0) { throw 'the board does not import with the bundled Python' }
Get-ChildItem $stage -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force

# 6. Inno Setup
$iscc = $env:ISCC
if (-not $iscc) { $iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source }
foreach ($c in "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
               "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") {
    if (-not $iscc -and (Test-Path $c)) { $iscc = $c }
}
if (-not $iscc) { throw 'ISCC.exe (Inno Setup 6) not found - winget install JRSoftware.InnoSetup' }
& $iscc "/DAppVersion=$version" (Join-Path $PSScriptRoot 'livery.iss')
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed' }

$exe = Join-Path $build "livery-setup-$version.exe"
Write-Host "built $exe"
Write-Host "sha256 $((Get-FileHash $exe -Algorithm SHA256).Hash)"
