# Builds Inzwi.exe and the Windows installer.
#   .\packaging\build.ps1                 # code + models + installer
#   .\packaging\build.ps1 -SkipInstaller  # just dist\Inzwi\Inzwi.exe
# Needs: the project's .venv (requirements.txt + requirements-tts.txt + pyinstaller), the speech
# models in .\models (scripts\download_speech_models.py, scripts\download_tts_models.py, Kokoro),
# and Inno Setup 6 for the installer.
param(
    [string]$Version = "0.1.0",
    [switch]$SkipInstaller
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"

Write-Host "== PyInstaller: dist\Inzwi\Inzwi.exe"
& $python -m PyInstaller --noconfirm --distpath dist --workpath build packaging\inzwi.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host "== Copying speech models next to the exe"
$models = Join-Path $root "dist\Inzwi\models"
New-Item -ItemType Directory -Force $models | Out-Null
foreach ($sub in "kokoro", "stt", "tts") {
    $src = Join-Path $root "models\$sub"
    if (Test-Path $src) {
        robocopy $src (Join-Path $models $sub) /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "copying models\$sub failed" }
    } else {
        Write-Warning "models\$sub is missing: that on-PC speech engine won't be in the build"
    }
}
$global:LASTEXITCODE = 0

if ($SkipInstaller) { return }

$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found (https://jrsoftware.org/isinfo.php)" }
Write-Host "== Inno Setup: installer\Inzwi-Setup-$Version.exe"
& $iscc "/DAppVersion=$Version" packaging\inzwi.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Get-Item "installer\Inzwi-Setup-$Version.exe" | Select-Object Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB) } }
