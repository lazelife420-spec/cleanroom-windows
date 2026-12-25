param(
    [string]$Executable = '',
    [string]$Report = '',
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $Executable) { $Executable = Join-Path $root 'dist\FinalZero\FinalZero.exe' }
if (-not $Report) { $Report = Join-Path $root ('build\native\packaged-smoke-' + [guid]::NewGuid().ToString('N') + '.json') }
$exePath = (Resolve-Path -LiteralPath $Executable).Path
$reportPath = [System.IO.Path]::GetFullPath($Report)
if (Test-Path -LiteralPath $reportPath) { throw 'Smoke verification requires a new report path.' }
if ($TimeoutSeconds -lt 1 -or $TimeoutSeconds -gt 180) { throw 'TimeoutSeconds must be between 1 and 180.' }
New-Item -ItemType Directory -Path (Split-Path -Parent $reportPath) -Force | Out-Null
$previousPlatform = $env:QT_QPA_PLATFORM
try {
    # Exercise Qt's real Windows platform plugin, including packaged DLL loading.
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
    $process = Start-Process -FilePath $exePath -ArgumentList @('--smoke-test', ('"' + $reportPath + '"')) -WorkingDirectory $root -WindowStyle Hidden -PassThru
    if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        throw "Packaged smoke timed out after $TimeoutSeconds seconds."
    }
    if ($process.ExitCode -ne 0) { throw "Packaged smoke exited with code $($process.ExitCode). Report: $reportPath" }
    if (-not (Test-Path -LiteralPath $reportPath)) { throw 'Packaged smoke produced no report.' }
    $result = Get-Content -LiteralPath $reportPath -Raw | ConvertFrom-Json
    foreach ($field in @('ok', 'receipt_saved', 'native_window_visible', 'registry_repair_and_restore', 'force_remove_and_restore', 'schedule_save_run_remove', 'tray_customization_saved')) {
        if ($result.$field -ne $true) { throw "Packaged smoke failed $field. Report: $reportPath" }
    }
    if ($result.legacy_ui_loaded -ne $false) { throw 'Retired UI modules loaded in the packaged app.' }
    if ($result.archived -ne 3 -or $result.restored -ne 3 -or $result.permanently_deleted -ne 1) { throw 'Packaged file round-trip counts did not match.' }
    if ($result.tray_available -and $result.tray_monitor_live -ne $true) { throw 'The available Windows tray did not provide live readings.' }
    Write-Output "Packaged Windows workflow passed: $reportPath"
    Write-Output ("Tray available: " + $result.tray_available + '; live readings: ' + $result.tray_monitor_live)
} finally {
    if ($null -eq $previousPlatform) { Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue }
    else { $env:QT_QPA_PLATFORM = $previousPlatform }
}
