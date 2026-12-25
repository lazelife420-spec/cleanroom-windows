# Child of the guarded Windows Sandbox acceptance runner. No host execution.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = 'C:\FinalZeroAcceptance\StandardUser'
$inputRoot = Join-Path $root 'Input'
$outputRoot = Join-Path $root 'Output'
$manifest = Get-Content -LiteralPath (Join-Path $inputRoot 'standard-manifest.json') -Raw | ConvertFrom-Json
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]$identity
$user = ($identity.Name -split '\\')[-1]
if ($manifest.kind -ne 'final-zero-sandbox-standard-user' -or
    $user -notmatch '^CRQual[a-f0-9]{8}$' -or $user -ne $manifest.username -or
    $identity.User.Value -ne $manifest.sid -or
    $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Standard-user acceptance requires its dedicated non-administrator Sandbox account.'
}
. (Join-Path $inputRoot 'monitor_smoke_contract.ps1')
$profileKey = 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $identity.User.Value
$profile = [Environment]::ExpandEnvironmentVariables((Get-ItemProperty -LiteralPath $profileKey).ProfileImagePath)
if (-not (Test-Path -LiteralPath $profile -PathType Container) -or
    -not $profile.StartsWith('C:\Users\', [StringComparison]::OrdinalIgnoreCase) -or
    $profile -match 'WDAGUtilityAccount') { throw 'The dedicated user profile was not loaded correctly.' }
# Start-Process credentials do not guarantee that inherited environment strings
# describe the new user. Derive the data locations from its loaded SID profile.
$env:USERPROFILE = $profile
$env:LOCALAPPDATA = Join-Path $profile 'AppData\Local'
$env:APPDATA = Join-Path $profile 'AppData\Roaming'
$env:TEMP = Join-Path $env:LOCALAPPDATA 'Temp'
$env:TMP = $env:TEMP
$env:USERNAME = $user
Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
$report = [ordered]@{ok=$false;identity=$identity.Name;sid=$identity.User.Value;elevated=$false;
    profile=$profile;local_appdata=$env:LOCALAPPDATA;monitor_standard_user_token_tested=$false;
    monitor_prior_release_upgrade_tested=$false;
    stage='starting';error='';checks=@()}
$checks = [Collections.Generic.List[object]]::new()
$owned = [Collections.Generic.List[Diagnostics.Process]]::new()
function Progress([string]$Stage) {
    $report.stage=$Stage
    $report.checks=@($checks.ToArray())
    [IO.File]::WriteAllText((Join-Path $outputRoot 'standard-user-progress.json'),($report | ConvertTo-Json -Depth 8),[Text.UTF8Encoding]::new($false))
}
function Check([string]$Name,[bool]$Pass,[object]$Detail='') {
    $checks.Add(@{name=$Name;passed=$Pass;details=$Detail})
    Progress $Name
    if(-not $Pass){throw "Standard-user check failed: $Name"}
}
function Start-Owned([string]$File,[string[]]$Arguments,[switch]$Visible) {
    $style=if($Visible){'Normal'}else{'Hidden'}
    $options=@{FilePath=$File;WorkingDirectory=$root;WindowStyle=$style;PassThru=$true}
    if($Arguments.Count){$options.ArgumentList=$Arguments}
    if([IO.Path]::GetFileName($File) -in @('FinalZero.exe','FoundryMonitor.exe')){
        $number=$owned.Count
        $options.RedirectStandardOutput=Join-Path $outputRoot "standard-process-$number.stdout.log"
        $options.RedirectStandardError=Join-Path $outputRoot "standard-process-$number.stderr.log"
    }
    $process=Start-Process @options
    [void]$process.Handle
    $owned.Add($process)
    return $process
}
function Wait-Owned([Diagnostics.Process]$Process,[string]$Stage,[int]$Seconds=90,[int[]]$AllowedCodes=@(0)) {
    Progress $Stage
    $deadline=[DateTime]::UtcNow.AddSeconds($Seconds)
    while(-not $Process.WaitForExit(1000)){
        if([DateTime]::UtcNow -gt $deadline){throw "Timed out: $Stage"}
        Progress $Stage
    }
    $code=$Process.ExitCode
    if($null -eq $code){throw "$Stage exited without an exit code from its retained process handle."}
    if($code -notin $AllowedCodes){throw "$Stage exited with $code."}
}
function Wait-UninstallCompletion([string]$LogPath,[int]$Seconds=30) {
    # The original uninstaller can exit before its temporary child completes.
    $deadline=[DateTime]::UtcNow.AddSeconds($Seconds)
    do{
        Progress 'Standard-user uninstall finalizing'
        $log=if(Test-Path -LiteralPath $LogPath -PathType Leaf){Get-Content -LiteralPath $LogPath -Raw}else{''}
        if($log -match '(?m)Log closed\.\s*$'){
            $success=$log -match 'Uninstallation process succeeded\.' -and
                $log -notmatch 'Receipt-association recovery requires attention|a receipt association could not be verified|Windows registry backup/restore failed|Could not run Windows registry backup/restore|Uninstallation process failed|Need to restart Windows\? Yes'
            Check 'Standard-user temporary uninstaller completed successfully' $success $LogPath
            return
        }
        Start-Sleep -Milliseconds 200
    }while([DateTime]::UtcNow -lt $deadline)
    throw 'Timed out waiting for the standard-user temporary uninstaller to close its log.'
}
function Wait-NativeWindow([Diagnostics.Process]$Process,[string]$TitlePattern='Final Zero') {
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    do{
        $Process.Refresh()
        if($Process.HasExited){throw 'Native standard-user app exited before opening its window.'}
        if($Process.MainWindowHandle -ne 0 -and $Process.MainWindowTitle -match $TitlePattern){
            if($Process.MainWindowTitle -match 'could not start|error|attention'){throw $Process.MainWindowTitle}
            return $Process.MainWindowTitle
        }
        Start-Sleep -Milliseconds 200
    }while([DateTime]::UtcNow -lt $deadline)
    throw 'Native standard-user app did not expose a Windows Qt window.'
}
function Check-MonitorPreserved([hashtable]$Expected,[string]$Stage) {
    foreach($path in $Expected.Keys){
        Check "Monitor standard-user $Stage preserves $([IO.Path]::GetFileName($path))" (
            (Test-Path -LiteralPath $path -PathType Leaf) -and
            (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -eq $Expected[$path])
    }
}
function Invoke-MonitorStandardUserAcceptance([string]$FinalZeroConfig,[string]$FinalZeroConfigHash) {
    if([IO.Path]::GetFileName($manifest.monitor_installer) -ne $manifest.monitor_installer -or
        $manifest.monitor_installer -notlike '*.exe' -or
        $manifest.monitor_sha256 -notmatch '^[A-Fa-f0-9]{64}$' -or
        $manifest.monitor_version -notmatch '^\d+\.\d+\.\d+$'){throw 'Invalid Monitor installer manifest.'}
    $installer=Join-Path $inputRoot $manifest.monitor_installer
    Check 'Monitor standard-user pinned installer hash' ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -eq $manifest.monitor_sha256)
    $appDir=Join-Path $env:LOCALAPPDATA 'Programs\Foundry Monitor Acceptance'
    $monitorProfile=Join-Path $env:LOCALAPPDATA 'FoundryMonitor'
    Check 'Monitor standard-user fresh profile' (-not (Test-Path -LiteralPath $monitorProfile))
    New-Item -ItemType Directory -Path $monitorProfile | Out-Null
    $history=Join-Path $monitorProfile 'actions.jsonl'
    $inspection=Join-Path $monitorProfile 'saved-inspection.txt'
    $entry=@{action='acceptance-preservation-fixture';run_id=$manifest.run_id;
        note='Synthetic retained history; no process action was executed.'}
    [IO.File]::WriteAllText($history,(($entry | ConvertTo-Json -Compress)+[Environment]::NewLine),[Text.UTF8Encoding]::new($false))
    [IO.File]::WriteAllText($inspection,('Standard-user synthetic inspection '+$manifest.run_id),[Text.UTF8Encoding]::new($false))
    $preferences=Join-Path $monitorProfile 'preferences.json'
    $settings=@{schema=1;tray_enabled=$true;close_to_tray=$false;interval_ms=2000;history_seconds=300;
        icons=@(@{mode='cpu';style='graph';primary='#6cb5eb';secondary='#efb45a'},
            @{mode='ram';style='number';primary='#d0a763';secondary='#66c8a4'},
            @{mode='disk';style='bars';primary='#91c89d';secondary='#f1bb75'},
            @{mode='network';style='graph';primary='#63c0db';secondary='#dc967c'},
            @{mode='gpu';style='graph';primary='#b99ee4';secondary='#80bca4'},
            @{mode='cpu_ram';style='bars';primary='#b9d186';secondary='#89bde6'});
        alerts=@{enabled=$false;cpu_threshold=95;ram_threshold=90;duration_seconds=15;cooldown_seconds=300}}
    [IO.File]::WriteAllText($preferences,($settings | ConvertTo-Json -Depth 6),[Text.UTF8Encoding]::new($false))
    $preserved=@{}
    foreach($path in @($history,$inspection,$preferences)){$preserved[$path]=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash}
    $preserved[$FinalZeroConfig]=$FinalZeroConfigHash
    $arguments=@('/VERYSILENT','/SUPPRESSMSGBOXES','/SP-','/NORESTART','/NOCLOSEAPPLICATIONS','/NORESTARTAPPLICATIONS',
        '/CURRENTUSER',('/DIR="'+$appDir+'"'),'/TASKS="desktopicon"')
    $setup=Start-Owned $installer ($arguments+('/LOG="'+(Join-Path $outputRoot 'standard-monitor-install.log')+'"'))
    Wait-Owned $setup 'Monitor per-user installation without elevation'
    $exe=Join-Path $appDir 'FoundryMonitor.exe'
    $uninstall='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{01F4AF79-6CB4-4E25-905B-512F22843128}_is1'
    $shortcut=Join-Path ([Environment]::GetFolderPath('Programs')) 'Foundry Monitor\Foundry Monitor.lnk'
    $desktop=Join-Path ([Environment]::GetFolderPath('Desktop')) 'Foundry Monitor.lnk'
    Check 'Monitor standard-user installed executable' (Test-Path -LiteralPath $exe -PathType Leaf)
    Check 'Monitor standard-user Qt runtime' (Test-Path -LiteralPath (Join-Path $appDir '_internal\PySide6\Qt6Core.dll') -PathType Leaf)
    Check 'Monitor standard-user uninstall registration' (Test-Path -LiteralPath $uninstall)
    $registration=Get-ItemProperty -LiteralPath $uninstall
    Check 'Monitor standard-user registered version and location' ($registration.DisplayVersion -eq $manifest.monitor_version -and
        $registration.InstallLocation.TrimEnd('\') -eq $appDir.TrimEnd('\'))
    Check 'Monitor standard-user start-menu shortcut' (Test-Path -LiteralPath $shortcut -PathType Leaf)
    Check 'Monitor standard-user desktop shortcut' (Test-Path -LiteralPath $desktop -PathType Leaf)
    $shell=New-Object -ComObject WScript.Shell
    try{$target=$shell.CreateShortcut($shortcut).TargetPath}finally{[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell)}
    Check 'Monitor standard-user shortcut target' ($target -eq $exe)
    Check-MonitorPreserved $preserved 'install'
    $exeHash=(Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
    $app=Start-Owned $exe @() -Visible
    $title=Wait-NativeWindow $app '^Foundry Monitor'
    Check 'Monitor normal native window under standard user' $true $title
    $busy=Start-Owned $installer ($arguments+('/LOG="'+(Join-Path $outputRoot 'standard-monitor-busy-upgrade.log')+'"'))
    Wait-Owned $busy 'Monitor standard-user refuses busy upgrade' 45 @(1,2,3,4,5,6,7,8)
    $app.Refresh()
    Check 'Monitor standard-user busy upgrade preserves app and executable' (-not $app.HasExited -and
        (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -eq $exeHash)
    $busy=Start-Owned (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
        ('/LOG="'+(Join-Path $outputRoot 'standard-monitor-busy-uninstall.log')+'"'))
    Wait-Owned $busy 'Monitor standard-user refuses busy uninstall' 45 @(1,2,3,4,5,6,7,8)
    $app.Refresh()
    Check 'Monitor standard-user busy uninstall preserves app and executable' (-not $app.HasExited -and
        (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -eq $exeHash)
    if(-not $app.CloseMainWindow()){throw 'Monitor standard-user native app refused idle close.'}
    Wait-Owned $app 'Monitor standard-user native window closed' 20
    Check-MonitorPreserved $preserved 'normal use and busy protection'
    $setup=Start-Owned $installer ($arguments+('/LOG="'+(Join-Path $outputRoot 'standard-monitor-reinstall.log')+'"'))
    Wait-Owned $setup 'Monitor standard-user reinstall'
    Check 'Monitor standard-user reinstall keeps version and executable' ((Test-Path -LiteralPath $exe -PathType Leaf) -and
        (Get-ItemProperty -LiteralPath $uninstall).DisplayVersion -eq $manifest.monitor_version)
    Check-MonitorPreserved $preserved 'reinstall'
    $smokePath=Join-Path $outputRoot 'standard-monitor-packaged-smoke.json'
    $smoke=Start-Owned $exe @('--smoke-test',('"'+$smokePath+'"'))
    Wait-Owned $smoke 'Monitor standard-user installed native process workflow'
    $result=Get-Content -LiteralPath $smokePath -Raw | ConvertFrom-Json
    Assert-MonitorSmokeReport $result
    Check 'Monitor standard-user packaged workflow passed' ($result.ok -eq $true -and
        @($result.checks).Count -ge 6 -and @($result.checks | Where-Object {$_.passed -ne $true}).Count -eq 0) $result.scope
    Check 'Monitor standard-user native capture saved' (Test-Path -LiteralPath ([IO.Path]::ChangeExtension($smokePath,'.png')) -PathType Leaf)
    Check-MonitorPreserved $preserved 'isolated smoke'
    foreach ($fixture in @('system','dump','handle','runtime')) {
        $refusedReport=Join-Path $root ('forbidden-monitor-'+$fixture+'-report.json')
        $refused=Start-Owned $exe @(('--windows-monitor-'+$fixture+'-acceptance'),('"'+$refusedReport+'"'))
        Wait-Owned $refused ('Monitor standard-user refuses '+$fixture+' fixture entry') 30 @(1)
        Check ('Monitor standard-user '+$fixture+' guard creates no report') (-not (Test-Path -LiteralPath $refusedReport))
    }
    $uninstallLog=Join-Path $outputRoot 'standard-monitor-uninstall.log'
    $remove=Start-Owned (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="'+$uninstallLog+'"'))
    Wait-Owned $remove 'Monitor standard-user uninstall'
    Wait-UninstallCompletion $uninstallLog
    Check-MonitorPreserved $preserved 'uninstall'
    Check 'Monitor standard-user uninstall removes executable' (-not (Test-Path -LiteralPath $exe))
    Check 'Monitor standard-user uninstall removes registration' (-not (Test-Path -LiteralPath $uninstall))
    Check 'Monitor standard-user uninstall removes start-menu shortcut' (-not (Test-Path -LiteralPath $shortcut))
    Check 'Monitor standard-user uninstall removes desktop shortcut' (-not (Test-Path -LiteralPath $desktop))
    if($manifest.PSObject.Properties.Name -contains 'previous_monitor_installer' -and $manifest.previous_monitor_installer){
        if([IO.Path]::GetFileName($manifest.previous_monitor_installer) -ne $manifest.previous_monitor_installer -or
            $manifest.previous_monitor_installer -notlike '*.exe' -or
            $manifest.previous_monitor_sha256 -notmatch '^[A-Fa-f0-9]{64}$' -or
            $manifest.previous_monitor_version -notmatch '^\d+\.\d+\.\d+$' -or
            $manifest.previous_monitor_version -eq $manifest.monitor_version){throw 'Invalid previous Monitor installer manifest.'}
        $previous=Join-Path $inputRoot $manifest.previous_monitor_installer
        Check 'Monitor standard-user pinned previous installer hash' ((Get-FileHash -LiteralPath $previous -Algorithm SHA256).Hash -eq $manifest.previous_monitor_sha256)
        $setup=Start-Owned $previous ($arguments+('/LOG="'+(Join-Path $outputRoot 'standard-monitor-prior-install.log')+'"'))
        Wait-Owned $setup 'Monitor standard-user previous release installation'
        Check 'Monitor standard-user genuine previous version registered' ((Get-ItemProperty -LiteralPath $uninstall).DisplayVersion -eq $manifest.previous_monitor_version)
        Check-MonitorPreserved $preserved 'previous release installation'
        $app=Start-Owned $exe @() -Visible
        [void](Wait-NativeWindow $app '^Foundry Monitor')
        $previousHash=(Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
        $busy=Start-Owned $installer ($arguments+('/LOG="'+(Join-Path $outputRoot 'standard-monitor-prior-busy-upgrade.log')+'"'))
        Wait-Owned $busy 'Monitor standard-user refuses running prior-release upgrade' 45 @(1,2,3,4,5,6,7,8)
        $app.Refresh()
        Check 'Monitor standard-user busy prior-release upgrade preserves app' (-not $app.HasExited -and
            (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -eq $previousHash)
        if(-not $app.CloseMainWindow()){throw 'Monitor standard-user previous-release window refused idle close.'}
        Wait-Owned $app 'Monitor standard-user previous-release window closed' 20
        $setup=Start-Owned $installer ($arguments+('/LOG="'+(Join-Path $outputRoot 'standard-monitor-genuine-upgrade.log')+'"'))
        Wait-Owned $setup 'Monitor standard-user genuine prior-release upgrade'
        Check 'Monitor standard-user upgraded candidate registered' ((Get-ItemProperty -LiteralPath $uninstall).DisplayVersion -eq $manifest.monitor_version)
        Check 'Monitor standard-user upgraded executable matches clean candidate' ((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -eq $exeHash)
        Check-MonitorPreserved $preserved 'genuine prior-release upgrade'
        $app=Start-Owned $exe @() -Visible
        [void](Wait-NativeWindow $app '^Foundry Monitor')
        if(-not $app.CloseMainWindow()){throw 'Monitor standard-user upgraded window refused idle close.'}
        Wait-Owned $app 'Monitor standard-user upgraded window closed' 20
        Check-MonitorPreserved $preserved 'upgraded normal launch'
        $smokePath=Join-Path $outputRoot 'standard-monitor-upgraded-smoke.json'
        $smoke=Start-Owned $exe @('--smoke-test',('"'+$smokePath+'"'))
        Wait-Owned $smoke 'Monitor standard-user upgraded native workflow' 120
        $result=Get-Content -LiteralPath $smokePath -Raw | ConvertFrom-Json
        Assert-MonitorSmokeReport $result
        Check 'Monitor standard-user upgraded workflow passed' ($result.ok -eq $true -and
            @($result.checks).Count -ge 6 -and @($result.checks | Where-Object {$_.passed -ne $true}).Count -eq 0)
        $uninstallLog=Join-Path $outputRoot 'standard-monitor-upgraded-uninstall.log'
        $remove=Start-Owned (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="'+$uninstallLog+'"'))
        Wait-Owned $remove 'Monitor standard-user upgraded uninstall'
        Wait-UninstallCompletion $uninstallLog
        Check-MonitorPreserved $preserved 'upgraded uninstall'
        Check 'Monitor standard-user upgraded uninstall removes app and registration' (-not (Test-Path -LiteralPath $exe) -and -not (Test-Path -LiteralPath $uninstall))
        Check 'Monitor standard-user upgraded uninstall removes shortcuts' (-not (Test-Path -LiteralPath $shortcut) -and -not (Test-Path -LiteralPath $desktop))
        $report.monitor_prior_release_upgrade_tested=$true
    }
    $report.monitor_standard_user_token_tested=$true
}
try{
    if([IO.Path]::GetFileName($manifest.installer) -ne $manifest.installer){throw 'Invalid installer filename.'}
    $installer=Join-Path $inputRoot $manifest.installer
    Check 'Pinned installer hash' ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -eq $manifest.sha256)
    $appDir=Join-Path $env:LOCALAPPDATA 'Programs\Final Zero Acceptance'
    $dataDir=Join-Path $env:LOCALAPPDATA 'Final Zero'
    $config=Join-Path $dataDir 'cleanup_config.yaml'
    Check 'Fresh standard-user profile' (-not (Test-Path -LiteralPath $dataDir))
    $arguments=@('/VERYSILENT','/SUPPRESSMSGBOXES','/SP-','/NORESTART','/NOCLOSEAPPLICATIONS','/NORESTARTAPPLICATIONS',
        '/CURRENTUSER',('/DIR="'+$appDir+'"'),'/TASKS="desktopicon"',('/LOG="'+(Join-Path $outputRoot 'standard-install.log')+'"'))
    $setup=Start-Owned $installer $arguments
    Wait-Owned $setup 'Per-user installation without elevation'
    $exe=Join-Path $appDir 'FinalZero.exe'
    Check 'Installed executable' (Test-Path -LiteralPath $exe -PathType Leaf)
    $uninstall='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{8B1F1A1E-5C3D-4D2A-9F6B-3A7C42D91E06}_is1'
    Check 'User uninstall registration' (Test-Path -LiteralPath $uninstall)
    Check 'Registered candidate version' ((Get-ItemProperty -LiteralPath $uninstall).DisplayVersion -eq $manifest.version)
    $app=Start-Owned $exe @() -Visible
    $title=Wait-NativeWindow $app
    Check 'Normal native window under standard user' $true $title
    Check 'Configuration belongs to standard user' (Test-Path -LiteralPath $config -PathType Leaf) $config
    Check 'Configuration generated from correct profile' ((Get-Content -LiteralPath $config -Raw) -match [regex]::Escape($profile))
    if(-not $app.CloseMainWindow()){throw 'Native app refused an idle close.'}
    Wait-Owned $app 'Standard-user native window closed' 20
    $configHash=(Get-FileHash -LiteralPath $config -Algorithm SHA256).Hash
    $smokePath=Join-Path $outputRoot 'standard-packaged-smoke.json'
    $smoke=Start-Owned $exe @('--smoke-test',('"'+$smokePath+'"'))
    Wait-Owned $smoke 'Standard-user installed workflow'
    $smokeResult=Get-Content -LiteralPath $smokePath -Raw | ConvertFrom-Json
    Check 'Standard-user packaged workflow passed' ($smokeResult.ok -eq $true) $smokeResult.system_test_scope
    $setup=Start-Owned $installer $arguments
    Wait-Owned $setup 'Standard-user reinstall'
    Check 'Reinstall preserves configuration' ((Get-FileHash -LiteralPath $config -Algorithm SHA256).Hash -eq $configHash)
    $uninstallLog=Join-Path $outputRoot 'standard-uninstall.log'
    $remove=Start-Owned (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="'+$uninstallLog+'"'))
    Wait-Owned $remove 'Standard-user uninstall'
    Wait-UninstallCompletion $uninstallLog
    Check 'Uninstall preserves configuration' ((Get-FileHash -LiteralPath $config -Algorithm SHA256).Hash -eq $configHash)
    Check 'Uninstall removes executable' (-not (Test-Path -LiteralPath $exe))
    Check 'Uninstall removes user registration' (-not (Test-Path -LiteralPath $uninstall))
    if($manifest.PSObject.Properties.Name -contains 'monitor_installer' -and $manifest.monitor_installer){
        Invoke-MonitorStandardUserAcceptance $config $configHash
    }
    $report.ok=$true
    Progress 'complete'
}catch{
    $report.error=$_.Exception.Message
    $processes=@()
    foreach($process in $owned){try{
        $process.Refresh()
        $row=[ordered]@{pid=$process.Id;name=$process.ProcessName;exited=$process.HasExited}
        if($process.HasExited){$row.exit_code=$process.ExitCode}else{
            $row.path=$process.Path;$row.window_handle=$process.MainWindowHandle.ToInt64();$row.window_title=$process.MainWindowTitle
        }
        $processes+=$row
    }catch{}}
    [IO.File]::WriteAllText((Join-Path $outputRoot 'standard-failure-processes.json'),($processes | ConvertTo-Json -Depth 5),[Text.UTF8Encoding]::new($false))
    $appLog=Join-Path $env:LOCALAPPDATA 'Final Zero\qt-desktop.log'
    if(Test-Path -LiteralPath $appLog -PathType Leaf){Copy-Item -LiteralPath $appLog -Destination (Join-Path $outputRoot 'standard-qt-desktop.log')}
    Progress 'failed'
}finally{
    foreach($process in $owned){try{$process.Refresh();if(-not $process.HasExited){Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue}}catch{}}
    $report.checks=@($checks.ToArray())
    [IO.File]::WriteAllText((Join-Path $outputRoot 'standard-user-report.json'),($report | ConvertTo-Json -Depth 8),[Text.UTF8Encoding]::new($false))
}
if(-not $report.ok){exit 1}
