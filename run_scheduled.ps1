param(
    [string]$PythonExe = 'python',
    [string]$ToolDir = $PSScriptRoot,
    [string]$ExePath = '',
    [string]$Config = '',
    [int]$PruneDays = 90,
    [switch]$Dedupe
)
$ErrorActionPreference = 'Stop'
# Historical tasks may still call this wrapper. It now uses the same native
# entry point as the Windows schedule and never invokes archive pruning.
if ($PSBoundParameters.ContainsKey('PruneDays')) {
    Write-Warning 'PruneDays is ignored. Scheduled cleanup only archives; delete archived copies explicitly in the app.'
}
$finalzeroArguments = @('--headless-clean')
if ($Config) { $finalzeroArguments += @('--config', $Config) }
if ($Dedupe) { $finalzeroArguments += '--dedupe' }
if (-not $ExePath) {
    foreach ($schedulerCandidate in @((Join-Path $ToolDir 'FinalZero.exe'), (Join-Path $ToolDir 'dist\FinalZero\FinalZero.exe'))) {
        if (Test-Path -LiteralPath $schedulerCandidate -PathType Leaf) { $ExePath = $schedulerCandidate; break }
    }
}
if ($ExePath) {
    if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) { throw 'Final Zero executable was not found.' }
    & $ExePath @finalzeroArguments
} else {
    & $PythonExe (Join-Path $ToolDir 'finalzero.py') @finalzeroArguments
}
exit $LASTEXITCODE
