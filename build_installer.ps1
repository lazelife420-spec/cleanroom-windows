param(
    [string]$IssFile = "installer.iss",
    [string]$Version = "",
    [string]$IsccPath = "",
    [switch]$CheckOnly
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition

# Locate the Inno Setup compiler
$iscc = $null
$searched = @()

if ($IsccPath) {
    $iscc = $IsccPath
    $searched += "explicit override: $IsccPath"
    if (-not (Test-Path $iscc)) {
        Write-Error "Explicit ISCC override not found: $IsccPath"
        exit 1
    }
}

if (-not $iscc) {
    $candidates = @(
        "${env:ProgramFiles}\Inno Setup 7\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
        "${env:LOCALAPPDATA}\Programs\Inno Setup 7\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
        "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe"
    )
    $searched = $candidates
    $iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if (-not $iscc) {
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmd) { $iscc = $cmd.Source }
    else { $searched += "PATH" }
}

if ($CheckOnly) {
    if ($iscc) {
        Write-Host "ISCC_FOUND=$iscc"
        exit 0
    }
    Write-Error "ISCC_NOT_FOUND. Searched:`n$($searched -join "`n")`nInstall Inno Setup from https://jrsoftware.org/isinfo.php (or 'winget install JRSoftware.InnoSetup') and re-run."
    exit 1
}

if (-not $iscc) {
    Write-Error "Inno Setup (ISCC.exe) not found. Searched:`n$($searched -join "`n")`nInstall it from https://jrsoftware.org/isinfo.php (or 'winget install JRSoftware.InnoSetup') and re-run."
    exit 1
}

if ($CheckOnly) {
    exit 0
}

$exe = Join-Path $scriptDir 'dist\Cleanroom.exe'
if (-not (Test-Path $exe)) {
    $exe = Join-Path $scriptDir 'dist\Cleanroom\Cleanroom.exe'
}
if (-not (Test-Path $exe)) {
    Write-Error "dist\Cleanroom.exe not found. Run build_exe.ps1 first."
    exit 1
}

$issPath = Join-Path $scriptDir $IssFile
$isccArgs = @($issPath)
if ($Version) {
    $isccArgs = @("/DAppVersion=$Version", $issPath)
    Write-Host "Installer version override: $Version"
}

Write-Host "Compiling installer with: $iscc"
& $iscc @isccArgs
if ($LASTEXITCODE -eq 0) {
    Write-Host "Installer built in dist\ (Cleanroom-Setup-*.exe)"
} else {
    Write-Error "Installer build failed with exit code $LASTEXITCODE"
    exit $LASTEXITCODE
}
