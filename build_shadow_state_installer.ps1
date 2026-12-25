param([string]$IsccPath='')
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$payload=Join-Path $root 'dist\ShadowState'
foreach($file in @('ShadowState.exe','_internal\PySide6\Qt6Core.dll','_internal\PySide6\plugins\platforms\qwindows.dll')) {
    if(-not (Test-Path -LiteralPath (Join-Path $payload $file) -PathType Leaf)){throw "Shadow State payload missing: $file"}
}
if(-not $IsccPath){
    $candidates=@((Join-Path $env:ProgramFiles 'Inno Setup 7\ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 7\ISCC.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 7\ISCC.exe'))
    $IsccPath=$candidates | Where-Object {Test-Path -LiteralPath $_ -PathType Leaf} | Select-Object -First 1
}
if(-not $IsccPath){throw 'Inno Setup is not installed. Supply -IsccPath.'}
$version = (& python -c "from foundry_monitor import VERSION; print(VERSION)").Trim()
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') { throw 'Cannot determine Shadow State version.' }
& python (Join-Path $root 'scripts\verify_monitor_package.py') --executable (Join-Path $payload 'ShadowState.exe') --product-name 'Shadow State' --company-name 'The Proof Foundry'
if ($LASTEXITCODE -ne 0) { throw 'Shadow State payload differs from the current source; rebuild before packaging.' }
& $IsccPath ('/DAppVersion=' + $version) (Join-Path $root 'ShadowState.iss')
if($LASTEXITCODE -ne 0){throw 'Shadow State installer compilation failed.'}
Write-Output (Join-Path $root ('dist\ShadowState-Setup-' + $version + '.exe'))
