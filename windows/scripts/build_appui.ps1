# Builds Inzwi's window (src/appui/windows, C# / WPF on .NET 10). Needs the .NET 10 SDK:
#   winget install Microsoft.DotNet.SDK.10
# Run from the project root:  powershell -ExecutionPolicy Bypass -File scripts\build_appui.ps1
# Without a build, Inzwi starts the classic Qt HUD instead.
$ErrorActionPreference = "Stop"
$project = Join-Path $PSScriptRoot "..\src\appui\windows\Inzwi.AppUI.csproj"
dotnet build $project -c Release -nologo
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Built: src\appui\windows\bin\Release\net10.0-windows\Inzwi.AppUI.exe"
