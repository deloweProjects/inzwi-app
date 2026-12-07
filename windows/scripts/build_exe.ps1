# Builds the dev copy of the app: exe\Inzwi\Inzwi.exe (PyInstaller one-folder, windowed).
#   .\scripts\build_exe.ps1
# Uses packaging\inzwi.spec. The speech models are NOT copied: the exe finds models\ (and .env)
# in the project root two folders up (see packaging\launcher.py). To make a standalone copy,
# put a models\ folder (kokoro, stt, tts) next to Inzwi.exe and a .env in %APPDATA%\Inzwi\.
# For the installer build (models copied, Inno Setup), use packaging\build.ps1 instead.
# Not "Stop": PyInstaller logs to stderr, which Windows PowerShell 5.1 would turn into an error.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
& $python -m PyInstaller --noconfirm --distpath exe --workpath build packaging\inzwi.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
$mb = [math]::Round(((Get-ChildItem exe\Inzwi -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB)
Write-Host "Built exe\Inzwi\Inzwi.exe ($mb MB). Log: $env:LOCALAPPDATA\Inzwi\inzwi.log"
