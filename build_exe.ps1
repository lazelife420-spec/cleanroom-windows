param(
    [string]$PythonExe = "python",
    [string]$Script = "startup_manager_gui.py",
    [string]$DistName = "Cleanroom",
    [switch]$OneFile,
    [switch]$Console
)

# Ensure PyInstaller is installed
& $PythonExe -m pip show pyinstaller 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "PyInstaller not found. Installing..."
    & $PythonExe -m pip install pyinstaller
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to install PyInstaller."
        exit 1
    }
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$absScript = Join-Path $scriptDir $Script

# Guard the tracked Cleanroom.spec by generating any PyInstaller spec into
# an untracked build directory. We record the tracked spec hash before the build
# and fail if it changed after or if the spec was deleted.
$specPath = Join-Path $scriptDir 'build\pyi-specs'
if (-not (Test-Path $specPath)) { New-Item -ItemType Directory -Path $specPath -Force | Out-Null }

$trackedSpec = Join-Path $scriptDir 'Cleanroom.spec'
if (-not (Test-Path $trackedSpec)) {
    Write-Error "TRACKED SPEC MISSING: Cleanroom.spec must exist before the build."
    exit 1
}
$expectedSpecHash = (Get-FileHash $trackedSpec -Algorithm SHA256).Hash

$versionFile = Join-Path $scriptDir 'build\version.txt'
& $PythonExe (Join-Path $scriptDir 'scripts\generate_version_file.py') $versionFile
if ($LASTEXITCODE -ne 0) {
    Write-Error "VERSION_FILE_GENERATION_FAILED: scripts\generate_version_file.py failed."
    exit 1
}

$opts = @('--name', $DistName, '--noconfirm', '--clean', '--specpath', $specPath, '--version-file', $versionFile)
if ($OneFile) { $opts += '--onefile' }
if (-not $Console) { $opts += '--noconsole' }

# App icon (exe resource + bundled for the window titlebar)
$iconPath = Join-Path $scriptDir 'assets\brand\cleanroom-icon.ico'
if (-not (Test-Path $iconPath)) {
    $iconPath = Join-Path $scriptDir 'icon.ico'
}
if (Test-Path $iconPath) {
    $opts += @('--icon', $iconPath)
    $opts += @('--add-data', "${iconPath};.")
}
$iconPng = Join-Path $scriptDir 'assets\brand\cleanroom-icon.png'
if (-not (Test-Path $iconPng)) {
    $iconPng = Join-Path $scriptDir 'icon.png'
}
if (Test-Path $iconPng) {
    $opts += @('--add-data', "${iconPng};.")
}

# Bundle the default config alongside the app
$configPath = Join-Path $scriptDir 'cleanup_config.yaml'
$opts += @('--add-data', "${configPath};.")

# Helper scripts the GUI shells out to (scheduling)
foreach ($ps1 in @('register_task.ps1', 'run_scheduled.ps1')) {
    $p = Join-Path $scriptDir $ps1
    if (Test-Path $p) { $opts += @('--add-data', "${p};.") }
}

# CustomTkinter themes/assets — required for packaged EXE (no runtime download)
$opts += @('--collect-all', 'customtkinter')
$opts += @('--copy-metadata', 'customtkinter')

$opts += $absScript

Write-Host "Running PyInstaller with: PyInstaller $($opts -join ' ')"

try {
    & $PythonExe -m PyInstaller @opts

    if ($LASTEXITCODE -ne 0) {
        Write-Error "Build failed with exit code $LASTEXITCODE"
        exit $LASTEXITCODE
    }

    if (-not (Test-Path $trackedSpec)) {
        Write-Error "TRACKED SPEC MISSING: Cleanroom.spec was deleted during the build."
        exit 1
    }

    $actualSpecHash = (Get-FileHash $trackedSpec -Algorithm SHA256).Hash
    if ($actualSpecHash -ne $expectedSpecHash) {
        Write-Error "TRACKED SPEC CHANGED: Cleanroom.spec was modified during the build. Expected hash $expectedSpecHash, found $actualSpecHash. A generated spec must never overwrite the tracked spec."
        exit 1
    }
    Write-Host "Tracked Cleanroom.spec unchanged."

    if ($OneFile) {
        Write-Host "Build complete: dist\$DistName.exe"
    } else {
        Write-Host "Build complete: dist\$DistName\$DistName.exe"
    }
} finally {
    if (Test-Path $specPath) {
        Remove-Item -Recurse -Force $specPath -ErrorAction SilentlyContinue
        Write-Host "Removed generated spec directory: $specPath"
    }
    if (Test-Path $versionFile) {
        Remove-Item -Force $versionFile -ErrorAction SilentlyContinue
        Write-Host "Removed generated version file: $versionFile"
    }
}
