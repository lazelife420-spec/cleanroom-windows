param([string]$PythonExe = 'python')
$ErrorActionPreference = 'Stop'
$env:PYTHONPATH = $PSScriptRoot
& $PythonExe -m foundry_monitor.version (Join-Path $PSScriptRoot 'build\monitor\version.txt')
if ($LASTEXITCODE -ne 0) { throw 'Shadow State version resource generation failed.' }
& $PythonExe -m PyInstaller --noconfirm --clean --distpath (Join-Path $PSScriptRoot 'dist') --workpath (Join-Path $PSScriptRoot 'build\monitor\pyinstaller') (Join-Path $PSScriptRoot 'ShadowState.spec')
if ($LASTEXITCODE -ne 0) { throw 'Shadow State build failed.' }
Write-Output ('Shadow State ready: ' + (Join-Path $PSScriptRoot 'dist\ShadowState\ShadowState.exe'))
