param(
    [string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\7 Days To Die"
)

$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$dllPath = Join-Path $scriptDir "bin\Release\LightSyncMod.dll"
$modInfoPath = Join-Path $scriptDir "ModInfo.xml"

if (-not (Test-Path $dllPath)) {
    throw "LightSyncMod.dll not found at $dllPath. Run 'dotnet build -c Release' first."
}

$targetDir = Join-Path $GameDir "Mods\LightSyncMod"
New-Item -ItemType Directory -Force -Path $targetDir | Out-Null

Copy-Item -Force $dllPath $targetDir
Copy-Item -Force $modInfoPath $targetDir

Write-Host "Installed LightSyncMod to: $targetDir" -ForegroundColor Green
Get-ChildItem $targetDir | Select-Object Name, Length, LastWriteTime
