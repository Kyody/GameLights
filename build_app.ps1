param(
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "=== Building Game Light Sync (clean shareable build — NO personal keys bundled) ===" -ForegroundColor Cyan

# Ensure 7D2D mod DLL is available to bundle for one-click install inside the app.
$modDll = Join-Path $root "7d2d-mod\bin\Release\LightSyncMod.dll"
$modXml = Join-Path $root "7d2d-mod\ModInfo.xml"
$dataArgs = @()
if ((Test-Path $modDll) -and (Test-Path $modXml)) {
    $dataArgs += "--add-data"
    $dataArgs += "$modDll;7d2d-mod"
    $dataArgs += "--add-data"
    $dataArgs += "$modXml;7d2d-mod"
    Write-Host "Bundling 7D2D mod files for one-click install." -ForegroundColor Green
} else {
    Write-Host "Warning: 7D2D mod Release DLL not found — app will still build without bundled mod." -ForegroundColor Yellow
}

# Intentionally DO NOT bundle bridge/config.json or tinytuya.json (per-user config lives in %APPDATA%\GameLightSync\).
$modeFlag = if ($OneFile) { "--onefile" } else { "--onedir" }

$pyArgs = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--windowed",
    $modeFlag,
    "--name", "GameLightSync",
    "--paths", "bridge",
    "--hidden-import", "adapters.seven_days",
    "--hidden-import", "adapters.minecraft",
    "--hidden-import", "adapters.animal_crossing_dolphin",
    "--hidden-import", "dolphin_memory_engine",
    "--hidden-import", "outputs.govee_lan",
    "--hidden-import", "outputs.tuya_feit",
    "--hidden-import", "outputs.console_sim",
    "--hidden-import", "pystray._win32"
) + $dataArgs + @("bridge\desktop_app.py")

python @pyArgs
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

Write-Host ""
Write-Host "Build complete! Output: $root\dist\GameLightSync" -ForegroundColor Green
Write-Host "Safe to share: your personal bridge\config.json and tinytuya.json were NOT bundled." -ForegroundColor Green
