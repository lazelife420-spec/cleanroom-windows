param([string]$PythonExe = 'python', [string]$Script = 'finalzero.py')
$ErrorActionPreference = 'Stop'
$buildRoot = $PSScriptRoot
$trackedSpec = Join-Path $buildRoot 'FinalZero.spec'
if (-not (Test-Path -LiteralPath $trackedSpec)) { throw 'TRACKED SPEC MISSING: FinalZero.spec is required.' }
if ($Script -ne 'finalzero.py') { throw 'Final Zero has one Qt entry point: finalzero.py.' }
& $PythonExe -m pip show pyinstaller 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    & $PythonExe -m pip install 'pyinstaller==6.16.0' 'pyinstaller-hooks-contrib==2025.8'
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller installation failed.' }
}
$expectedSpecHash = (Get-FileHash -LiteralPath $trackedSpec -Algorithm SHA256).Hash
$versionFile = Join-Path $buildRoot 'build\native\version.txt'
New-Item -ItemType Directory -Path (Split-Path -Parent $versionFile) -Force | Out-Null
& $PythonExe (Join-Path $buildRoot 'scripts\generate_version_file.py') $versionFile
if ($LASTEXITCODE -ne 0) { throw 'VERSION_FILE_GENERATION_FAILED' }
& $PythonExe -m PyInstaller --noconfirm --clean --distpath (Join-Path $buildRoot 'dist') --workpath (Join-Path $buildRoot 'build\native\pyinstaller') $trackedSpec
if ($LASTEXITCODE -ne 0) { throw 'Qt build failed.' }
if (-not (Test-Path -LiteralPath $trackedSpec)) { throw 'TRACKED SPEC MISSING after build.' }
if ((Get-FileHash -LiteralPath $trackedSpec -Algorithm SHA256).Hash -ne $expectedSpecHash) { throw 'TRACKED SPEC CHANGED during build.' }
Write-Host ('Build ready: ' + (Join-Path $buildRoot 'dist\FinalZero\FinalZero.exe'))
