param(
    [string]$Installer = '',
    [string]$PreviousInstaller = '',
    [string]$PreviousVersion = '',
    [string]$OutputDirectory = '',
    [string]$MonitorInstaller = '',
    [string]$PreviousMonitorInstaller = '',
    [string]$PreviousMonitorVersion = ''
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$sandbox = Join-Path $env:SystemRoot 'System32\WindowsSandbox.exe'
if (-not (Test-Path -LiteralPath $sandbox)) { throw 'Windows Sandbox is not installed.' }
if (-not $Installer) {
    $versionFromSource = (& python -c "import brand; print(brand.APP_VERSION)").Trim()
    if ($LASTEXITCODE -ne 0 -or $versionFromSource -notmatch '^\d+\.\d+\.\d+$') { throw 'Cannot determine candidate version; pass -Installer.' }
    $Installer = Join-Path $root ('dist\FinalZero-Setup-' + $versionFromSource + '.exe')
}
$installerFile = Get-Item -LiteralPath $Installer
$version = $installerFile.VersionInfo.ProductVersion
if ($version -notmatch '^\d+\.\d+\.\d+') { throw 'Installer version resource is missing.' }
$version = ($version -split '\.')[0..2] -join '.'
$runId = [guid]::NewGuid().ToString('N')
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $root ('build\windows-acceptance\' + $runId) }
$runRoot = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $runRoot) { throw 'Use a new acceptance output directory.' }
$inputPath = Join-Path $runRoot 'input'
$outputPath = Join-Path $runRoot 'output'
New-Item -ItemType Directory -Path $inputPath,$outputPath -Force | Out-Null
Copy-Item -LiteralPath $installerFile.FullName -Destination $inputPath
foreach ($name in @('windows_install_acceptance.ps1', 'windows_standard_user_acceptance.ps1', 'monitor_smoke_contract.ps1')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $inputPath
}
$manifest = [ordered]@{
    kind='cleanroom-windows-sandbox-acceptance'; run_id=$runId
    installer=$installerFile.Name; sha256=(Get-FileHash -LiteralPath $installerFile.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    version=$version
}
if ($PreviousInstaller) {
    $previousFile = Get-Item -LiteralPath $PreviousInstaller
    if (-not $PreviousVersion) { throw 'Supply the published version for the previous installer.' }
    if ($previousFile.Name -eq $installerFile.Name) { throw 'Baseline and candidate filenames must differ.' }
    Copy-Item -LiteralPath $previousFile.FullName -Destination $inputPath
    $manifest.previous_installer=$previousFile.Name
    $manifest.previous_sha256=(Get-FileHash -LiteralPath $previousFile.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $manifest.previous_version=$PreviousVersion
}
if ($MonitorInstaller) {
    $monitorFile = Get-Item -LiteralPath $MonitorInstaller
    $monitorVersion = $monitorFile.VersionInfo.ProductVersion
    if ($monitorVersion -notmatch '^\d+\.\d+\.\d+') { throw 'Monitor installer version resource is missing.' }
    if ($monitorFile.Name -eq $installerFile.Name -or
        ($PreviousInstaller -and $monitorFile.Name -eq $previousFile.Name)) {
        throw 'The Monitor installer must have its own filename.'
    }
    Copy-Item -LiteralPath $monitorFile.FullName -Destination $inputPath
    $manifest.monitor_installer=$monitorFile.Name
    $manifest.monitor_sha256=(Get-FileHash -LiteralPath $monitorFile.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $manifest.monitor_version=($monitorVersion -split '\.')[0..2] -join '.'
}
if ($PreviousMonitorInstaller) {
    if (-not $MonitorInstaller -or $PreviousMonitorVersion -notmatch '^\d+\.\d+\.\d+$') {
        throw 'Monitor upgrade testing requires the candidate and the previous Monitor version.'
    }
    $previousMonitorFile = Get-Item -LiteralPath $PreviousMonitorInstaller
    if (Test-Path -LiteralPath (Join-Path $inputPath $previousMonitorFile.Name)) {
        throw 'The previous Monitor installer must have its own filename.'
    }
    $resourceVersion = ($previousMonitorFile.VersionInfo.ProductVersion -split '\.')[0..2] -join '.'
    if ($resourceVersion -ne $PreviousMonitorVersion -or $PreviousMonitorVersion -eq $manifest.monitor_version) {
        throw 'The previous Monitor version must match its resource and differ from the candidate.'
    }
    Copy-Item -LiteralPath $previousMonitorFile.FullName -Destination $inputPath
    $manifest.previous_monitor_installer=$previousMonitorFile.Name
    $manifest.previous_monitor_sha256=(Get-FileHash -LiteralPath $previousMonitorFile.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $manifest.previous_monitor_version=$PreviousMonitorVersion
}
$manifest | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $inputPath 'acceptance-manifest.json') -Encoding utf8
$inputXml = [Security.SecurityElement]::Escape($inputPath)
$outputXml = [Security.SecurityElement]::Escape($outputPath)
$configuration = @"
<Configuration>
  <VGpu>Disable</VGpu><Networking>Disable</Networking>
  <AudioInput>Disable</AudioInput><VideoInput>Disable</VideoInput>
  <ClipboardRedirection>Disable</ClipboardRedirection><PrinterRedirection>Disable</PrinterRedirection>
  <MemoryInMB>4096</MemoryInMB>
  <MappedFolders>
    <MappedFolder><HostFolder>$inputXml</HostFolder><SandboxFolder>C:\FinalZeroInput</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
    <MappedFolder><HostFolder>$outputXml</HostFolder><SandboxFolder>C:\FinalZeroOutput</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>
  </MappedFolders>
  <LogonCommand><Command>powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\FinalZeroInput\windows_install_acceptance.ps1</Command></LogonCommand>
</Configuration>
"@
$configPath = Join-Path $runRoot 'acceptance.wsb'
$configuration | Set-Content -LiteralPath $configPath -Encoding utf8
$process = Start-Process -FilePath $sandbox -ArgumentList ('"' + $configPath + '"') -WindowStyle Hidden -PassThru
[pscustomobject]@{RunRoot=$runRoot;LauncherPid=$process.Id;Report=(Join-Path $outputPath 'acceptance-report.json')} | ConvertTo-Json
