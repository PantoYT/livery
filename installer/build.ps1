# Builds build\livery-setup-<version>.exe: livery's code + an embeddable Python with textual,
# packed by Inno Setup. Runs locally (with Inno Setup installed) and in GitHub Actions.
#
#     powershell -ExecutionPolicy Bypass -File installer\build.ps1
#
# The version comes from VERSION. The code is what git tracks (git archive), so nothing local
# or private (packs.json, state/, build output) can end up in the installer.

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
foreach ($dev in '.github', 'installer', '.gitattributes', '.gitignore', 'install.ps1', 'livery-listen.vbs') {
    $p = Join-Path $stage $dev
    if (Test-Path $p) { Remove-Item $p -Recurse -Force }
}

# 2. embeddable Python (python.org, signed by the PSF)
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

# 3. textual (the board) for that Python - pure-Python wheels
$short = ($PythonVersion -split '\.')[0..1] -join '.'
python -m pip install textual --target (Join-Path $py 'Lib\site-packages') --only-binary=:all: `
    --platform win_amd64 --python-version $short --implementation cp --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw 'pip could not fetch textual' }

# 4. the bundled Python must really run livery
$env:LIVERY_HOME = Join-Path $build 'selftest-home'
& (Join-Path $py 'python.exe') (Join-Path $stage 'livery.py') selftest
$rc = $LASTEXITCODE
Remove-Item Env:LIVERY_HOME
if ($rc -ne 0) { throw 'livery selftest failed with the bundled Python' }
& (Join-Path $py 'python.exe') -c "import textual, livery_tui; print('board imports: textual', textual.__version__)"
if ($LASTEXITCODE -ne 0) { throw 'the board does not import with the bundled Python' }
Get-ChildItem $stage -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force

# 5. Inno Setup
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
