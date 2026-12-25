param(
    [string]$TaskName = 'FinalZeroDaily',
    [string]$Time = '02:00',
    [ValidateSet('DAILY', 'WEEKLY')][string]$Schedule = 'DAILY',
    [string]$Days = '',
    [string]$ExePath = '',
    [string]$PythonExe = 'python',
    [switch]$Dedup,
    [switch]$RunNow
)
$ErrorActionPreference = 'Stop'
# Compatibility shortcut: scheduling is owned by the single native Qt app.
# Existing command-line schedule parameters never silently create a different task.
Write-Host 'Set the time, weekdays, and duplicate option on the native Schedule page, then choose Save schedule.'
if ($PSBoundParameters.ContainsKey('Time') -or $PSBoundParameters.ContainsKey('Schedule') -or
    $PSBoundParameters.ContainsKey('Days') -or $Dedup -or $RunNow -or $TaskName -ne 'FinalZeroDaily') {
    Write-Warning 'Legacy scheduling arguments are not applied automatically. Review them in the Final Zero Schedule page.'
}
if ($ExePath) {
    if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) { throw 'Final Zero executable was not found.' }
    & $ExePath --tab schedule
} else {
    $schedulerExe = $null
    foreach ($candidate in @((Join-Path $PSScriptRoot 'FinalZero.exe'), (Join-Path $PSScriptRoot 'dist\FinalZero\FinalZero.exe'))) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $schedulerExe = $candidate; break }
    }
    if ($schedulerExe) {
        & $schedulerExe --tab schedule
    } else {
        $sourceEntry = Join-Path $PSScriptRoot 'finalzero.py'
        if (-not (Test-Path -LiteralPath $sourceEntry -PathType Leaf)) {
            throw 'FinalZero.exe was not found beside this script. Repair the installation or supply -ExePath.'
        }
        & $PythonExe $sourceEntry --tab schedule
    }
}
if ($LASTEXITCODE -ne 0) { throw ('Final Zero could not open the Schedule page. Exit code: ' + $LASTEXITCODE) }
