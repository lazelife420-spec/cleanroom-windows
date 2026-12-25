param([string]$Executable = '', [string]$Report = '', [int]$TimeoutSeconds = 60)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $Executable) { $Executable = Join-Path $root 'dist\FoundryMonitor\FoundryMonitor.exe' }
if (-not $Report) { $Report = Join-Path $root ('build\monitor\packaged-smoke-' + [guid]::NewGuid().ToString('N') + '.json') }
$exePath = (Resolve-Path -LiteralPath $Executable).Path
$reportPath = [System.IO.Path]::GetFullPath($Report)
if (Test-Path -LiteralPath $reportPath) { throw 'Monitor smoke requires a new report path.' }
if ($TimeoutSeconds -lt 5 -or $TimeoutSeconds -gt 180) { throw 'TimeoutSeconds must be 5..180.' }
New-Item -ItemType Directory -Path (Split-Path -Parent $reportPath) -Force | Out-Null
$previousPlatform = $env:QT_QPA_PLATFORM
try {
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
    $ownedProcess = Start-Process -FilePath $exePath -ArgumentList @('--smoke-test', ('"' + $reportPath + '"')) -WorkingDirectory $root -WindowStyle Hidden -PassThru
    if (-not $ownedProcess.WaitForExit($TimeoutSeconds * 1000)) {
        # This handle belongs to the process launched above, never a host PID search.
        $ownedProcess.Kill()
        throw "Monitor smoke timed out after $TimeoutSeconds seconds."
    }
    if ($ownedProcess.ExitCode -ne 0) { throw "Monitor smoke exited with code $($ownedProcess.ExitCode)." }
    if (-not (Test-Path -LiteralPath $reportPath)) { throw 'Monitor smoke produced no report.' }
    $result = Get-Content -LiteralPath $reportPath -Raw | ConvertFrom-Json
    if ($result.ok -ne $true -or $result.error) { throw "Monitor smoke failed. Report: $reportPath" }
    . (Join-Path $PSScriptRoot 'monitor_smoke_contract.ps1')
    Assert-MonitorSmokeReport $result
    $capture = [System.IO.Path]::ChangeExtension($reportPath, '.png')
    if (-not (Test-Path -LiteralPath $capture -PathType Leaf) -or (Get-Item -LiteralPath $capture).Length -eq 0) {
        throw 'Monitor smoke produced no native screenshot.'
    }
    Write-Output "Packaged Monitor passed all $(@($result.checks).Count) checks: $reportPath"
} finally {
    if ($null -eq $previousPlatform) { Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue }
    else { $env:QT_QPA_PLATFORM = $previousPlatform }
}
