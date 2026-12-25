# Runs only inside an explicitly prepared Windows Sandbox guest. Never on the host.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$inputRoot = 'C:\FinalZeroInput'
$outputRoot = 'C:\FinalZeroOutput'
$workRoot = 'C:\FinalZeroAcceptance'
$manifestPath = Join-Path $inputRoot 'acceptance-manifest.json'
if ($env:USERNAME -ne 'WDAGUtilityAccount' -or
    -not (Test-Path -LiteralPath $manifestPath -PathType Leaf) -or
    -not (Test-Path -LiteralPath $outputRoot -PathType Container)) {
    throw 'This acceptance runner requires the prepared WDAGUtilityAccount Sandbox guest and mapped input/output folders.'
}
$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
if ($manifest.kind -ne 'cleanroom-windows-sandbox-acceptance' -or
    $manifest.run_id -notmatch '^[a-f0-9]{32}$') {
    throw 'Invalid guest acceptance manifest.'
}
. (Join-Path $inputRoot 'monitor_smoke_contract.ps1')
if (Test-Path -LiteralPath $workRoot) { throw 'Acceptance workspace already exists; use a fresh Sandbox.' }
New-Item -ItemType Directory -Path $workRoot -Force | Out-Null
$script:ownedProcesses = [Collections.Generic.List[Diagnostics.Process]]::new()
$script:windowProcesses = @{}
$script:standardUserToRemove = $null
$script:launchCounter = 0
$script:checks = [Collections.Generic.List[object]]::new()
$script:report = [ordered]@{
    schema = 1; run_id = $manifest.run_id; ok = $false; stage = 'starting'
    started_utc = [DateTime]::UtcNow.ToString('o'); completed_utc = $null; error = ''
    windows = [Environment]::OSVersion.VersionString
    identity = $env:USERNAME
    elevated = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    standard_user_token_tested = $false
    real_scheduler_tested = $false
    real_uninstaller_queue_tested = $false
    monitor_installer_tested = $false
    monitor_standard_user_token_tested = $false
    monitor_prior_release_upgrade_tested = $false
    monitor_standard_user_upgrade_tested = $false
    monitor_real_service_lifecycle_tested = $false
    prior_release_upgrade_tested = $false
    historical_association_reassignment_tested = $false
    checks = @()
    limitations = @('Current-user install mode is distinct from a non-administrator process token.',
                   'The normal packaged workflow uses isolated registry and task adapters.',
                   'A genuine prior-release upgrade requires the optional previous-installer manifest fields.',
                   'Foundry Monitor installer checks require the optional Monitor installer; its current-user mode does not prove a non-administrator token.')
}

function Write-ProgressReport([string]$Stage) {
    $script:report.stage = $Stage
    $script:report.checks = @($script:checks.ToArray())
    $json = $script:report | ConvertTo-Json -Depth 12
    [IO.File]::WriteAllText((Join-Path $outputRoot 'acceptance-progress.json'), $json, [Text.UTF8Encoding]::new($false))
}

function Add-Check([string]$Name, [bool]$Passed, [object]$Details = '') {
    $script:checks.Add([ordered]@{name=$Name; passed=$Passed; details=$Details; utc=[DateTime]::UtcNow.ToString('o')})
    Write-ProgressReport $Name
    if (-not $Passed) { throw "Acceptance failed: $Name - $Details" }
}

function Resolve-PinnedInput([string]$Name, [string]$Sha256) {
    if ([IO.Path]::GetFileName($Name) -ne $Name -or $Name -notlike '*.exe' -or $Sha256 -notmatch '^[A-Fa-f0-9]{64}$') {
        throw 'Installer manifest must name a pinned EXE directly inside the input folder.'
    }
    $path = Join-Path $inputRoot $Name
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $Sha256) { throw 'Installer hash does not match the prepared input.' }
    return $path
}

function Start-OwnedProcess([string]$File, [string[]]$Arguments, [string]$Directory = $workRoot, [switch]$Visible) {
    $style = if ($Visible) { 'Normal' } else { 'Hidden' }
    $parameters = @{FilePath=$File; WorkingDirectory=$Directory; WindowStyle=$style; PassThru=$true}
    if ($Arguments.Count) { $parameters.ArgumentList = $Arguments }
    if ([IO.Path]::GetFileName($File) -in @('FinalZero.exe', 'FoundryMonitor.exe')) {
        $script:launchCounter++
        $parameters.RedirectStandardOutput = Join-Path $outputRoot ("process-$($script:launchCounter).stdout.log")
        $parameters.RedirectStandardError = Join-Path $outputRoot ("process-$($script:launchCounter).stderr.log")
    }
    $process = Start-Process @parameters
    if ($null -eq $process) { throw "No process handle returned for $File" }
    [void]$process.Handle
    $script:ownedProcesses.Add($process)
    return $process
}

function Capture-FailureDiagnostics {
    $processes = @()
    foreach ($process in $script:ownedProcesses) {
        try {
            $process.Refresh()
            $row = [ordered]@{pid=$process.Id;name=$process.ProcessName;exited=$process.HasExited}
            if ($process.HasExited) { $row.exit_code=$process.ExitCode }
            else { $row.path=$process.Path; $row.window_handle=$process.MainWindowHandle.ToInt64(); $row.window_title=$process.MainWindowTitle }
            $processes += $row
        } catch { $processes += @{inspection_error=$_.Exception.Message} }
    }
    [IO.File]::WriteAllText((Join-Path $outputRoot 'failure-processes.json'),($processes | ConvertTo-Json -Depth 5),[Text.UTF8Encoding]::new($false))
    $appLog=Join-Path $env:LOCALAPPDATA 'Final Zero\qt-desktop.log'
    if (Test-Path -LiteralPath $appLog -PathType Leaf) {
        Copy-Item -LiteralPath $appLog -Destination (Join-Path $outputRoot 'guest-qt-desktop.log')
    }
}

function Wait-Exit([Diagnostics.Process]$Process, [string]$Stage, [int]$Seconds = 120, [int[]]$Allowed = @(0)) {
    $deadline = [DateTime]::UtcNow.AddSeconds($Seconds)
    Write-ProgressReport $Stage
    while (-not $Process.WaitForExit(1000)) {
        if ([DateTime]::UtcNow -gt $deadline) { throw "Timed out: $Stage (owned PID $($Process.Id))" }
        Write-ProgressReport $Stage
    }
    $code = $Process.ExitCode
    if ($null -eq $code) { throw "$Stage exited but its retained process handle did not provide an exit code." }
    if ($code -notin $Allowed) { throw "$Stage exited with $code." }
    return $code
}

function Wait-UninstallCompletion([string]$LogPath, [string]$Stage, [int]$Seconds = 30) {
    # Inno's original unins000.exe can exit while its temporary child is still
    # running usPostUninstall. Require that child's closed, successful log before
    # checking registry state or starting the next installation.
    $deadline = [DateTime]::UtcNow.AddSeconds($Seconds)
    do {
        Write-ProgressReport "$Stage finalizing"
        $log = if (Test-Path -LiteralPath $LogPath -PathType Leaf) { Get-Content -LiteralPath $LogPath -Raw } else { '' }
        if ($log -match '(?m)Log closed\.\s*$') {
            $success = $log -match 'Uninstallation process succeeded\.' -and
                $log -notmatch 'Receipt-association recovery requires attention|a receipt association could not be verified|Windows registry backup/restore failed|Could not run Windows registry backup/restore|Uninstallation process failed|Need to restart Windows\? Yes'
            Add-Check "$Stage temporary uninstaller completed successfully" $success $LogPath
            return
        }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Timed out waiting for the temporary uninstaller to close its log: $Stage ($LogPath)"
}

function Wait-Window([Diagnostics.Process]$Process, [string]$Stage, [string]$TitlePattern = 'Final Zero') {
    $deadline = [DateTime]::UtcNow.AddSeconds(25)
    $candidates = @{$Process.Id = $Process}
    Write-ProgressReport $Stage
    do {
        foreach ($candidate in @($candidates.Values)) {
            $candidate.Refresh()
            if ($candidate.HasExited) { continue }
            if ($candidate.MainWindowHandle -ne 0) {
                $title = $candidate.MainWindowTitle
                if ($title -match 'could not start|error|attention') { throw "$Stage displayed an error window: $title" }
                if ($title -match $TitlePattern) {
                    $script:windowProcesses[$Process.Id] = $candidate
                    return $title
                }
            }
            # Historical PyInstaller onefile runs its GUI in a same-executable
            # child. Follow only descendants of the process started here.
            foreach ($child in @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($candidate.Id)")) {
                if ($child.Name -eq ($Process.ProcessName + '.exe') -and -not $candidates.ContainsKey([int]$child.ProcessId)) {
                    $handle = Get-Process -Id $child.ProcessId -ErrorAction SilentlyContinue
                    if ($handle) {
                        [void]$handle.Handle
                        $candidates[[int]$child.ProcessId] = $handle
                        $script:ownedProcesses.Add($handle)
                    }
                }
            }
        }
        $Process.Refresh()
        if ($Process.HasExited -and @($candidates.Values | Where-Object { -not $_.HasExited }).Count -eq 0) {
            throw "$Stage exited before opening its window (code $($Process.ExitCode))."
        }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "$Stage did not expose a native window."
}

function Close-IdleWindow([Diagnostics.Process]$Process, [string]$Stage) {
    # Only windows launched here with no active file operation are closed.
    $window = if ($script:windowProcesses.ContainsKey($Process.Id)) { $script:windowProcesses[$Process.Id] } else { $Process }
    if (-not $window.CloseMainWindow()) { throw "$Stage did not accept WM_CLOSE." }
    [void](Wait-Exit $Process "$Stage closed" 15)
}

function Invoke-Installer([string]$Installer, [string]$Mode, [string]$AppDir, [string]$Label) {
    $modeFlag = if ($Mode -eq 'current-user') { '/CURRENTUSER' } else { '/ALLUSERS' }
    $log = Join-Path $outputRoot ($Label + '.log')
    $arguments = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/SP-', '/NORESTART', '/NORESTARTAPPLICATIONS',
                   '/NOCLOSEAPPLICATIONS', '/RESTARTEXITCODE=3010', $modeFlag,
                   ('/DIR="' + $AppDir + '"'), '/TASKS="desktopicon"', ('/LOG="' + $log + '"'))
    $process = Start-OwnedProcess $Installer $arguments
    $code = Wait-Exit $process $Label 120 @(0, 3010)
    Add-Check "$Label no reboot required" ($code -eq 0) $code
}

function Check-BusyProtection([string]$Installer, [string]$Mode, [string]$AppDir, [Diagnostics.Process]$Running, [string]$Label, [string]$ExecutableName = 'FinalZero.exe') {
    $modeFlag = if ($Mode -eq 'current-user') { '/CURRENTUSER' } else { '/ALLUSERS' }
    $exe = Join-Path $AppDir $ExecutableName
    $before = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
    $setup = Start-OwnedProcess $Installer @('/VERYSILENT','/SUPPRESSMSGBOXES','/SP-','/NORESTART','/NOCLOSEAPPLICATIONS',
        '/NORESTARTAPPLICATIONS',$modeFlag,('/DIR="' + $AppDir + '"'),('/LOG="' + (Join-Path $outputRoot "$Label-busy-upgrade.log") + '"'))
    [void](Wait-Exit $setup "$Label refuses busy upgrade" 45 @(1,2,3,4,5,6,7,8))
    $Running.Refresh()
    Add-Check "$Label busy upgrade preserves running process" (-not $Running.HasExited)
    Add-Check "$Label busy upgrade preserves executable" ((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -eq $before)
}

function Get-PreservedHashes([string[]]$Paths) {
    $hashes = [ordered]@{}
    foreach ($path in $Paths) { $hashes[$path] = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash }
    return $hashes
}

function Assert-Preserved([object]$Expected, [string]$Label) {
    foreach ($path in $Expected.Keys) {
        $exists = Test-Path -LiteralPath $path -PathType Leaf
        $matches = $exists -and (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -eq $Expected[$path]
        Add-Check "$Label preserves $([IO.Path]::GetFileName($path))" $matches $path
    }
}

function Seed-IntegrationFixtures([string]$Mode,[string]$Exe,[string]$Config) {
    $tag=$manifest.run_id.Substring(0,12)
    $base='Software\Classes\Directory\shell\'
    $owned=$base+'Final Zero.AcceptanceOwned.'+$tag
    $foreign=$base+'Final Zero.AcceptanceForeign.'+$tag
    $foreignProgId='FinalZeroAcceptanceForeign.'+$tag
    $foreignCommand='"'+$env:SystemRoot+'\System32\cmd.exe" /c exit 0'
    foreach($spec in @(@($owned,('"'+$Exe+'" --open-tab archive')),@($foreign,$foreignCommand),
                      @(('Software\Classes\'+$foreignProgId+'\shell\open'),$foreignCommand))){
        $key=[Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($spec[0]+'\command')
        try{$key.SetValue('',$spec[1])}finally{$key.Dispose()}
    }
    # Reassign only the disposable guest's test association before uninstall.
    # Cleanup must preserve a later owner instead of deleting the whole key.
    $extension=[Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Software\Classes\.finalzero-receipt')
    try{$extension.SetValue('',$foreignProgId)}finally{$extension.Dispose()}
    $scheduler=New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $folder=$scheduler.GetFolder('\')
    $foreignTask='FinalZeroAcceptanceForeign-'+$tag
    foreach($name in @('FinalZeroDaily',$foreignTask)){
        $existing=$null
        try{$existing=$folder.GetTask($name)}catch{}
        if($existing){throw "Refusing to replace an existing task fixture name: $name"}
        $definition=$scheduler.NewTask(0)
        $definition.RegistrationInfo.Description='Disposable Final Zero acceptance fixture; disabled and never executed.'
        $definition.Settings.Enabled=$false
        $definition.Settings.AllowDemandStart=$false
        $definition.Principal.UserId=[Security.Principal.WindowsIdentity]::GetCurrent().Name
        $definition.Principal.LogonType=3
        $definition.Principal.RunLevel=0
        $action=$definition.Actions.Create(0)
        if($name -eq 'FinalZeroDaily' -and $Mode -eq 'current-user'){
            $action.Path=$Exe
            $action.Arguments='--headless-clean --config "'+$Config+'"'
        }else{
            $action.Path=$env:SystemRoot+'\System32\cmd.exe'
            $action.Arguments='/c exit 0'
        }
        [void]$folder.RegisterTaskDefinition($name,$definition,2,$definition.Principal.UserId,$null,3)
    }
    return @{owned=$owned;foreign=$foreign;foreign_command=$foreignCommand;foreign_progid=$foreignProgId;foreign_task=$foreignTask;owned_task=($Mode -eq 'current-user')}
}

function Check-IntegrationCleanup([object]$Fixture,[string]$Label) {
    $registry=[Microsoft.Win32.Registry]::CurrentUser
    $owned=$registry.OpenSubKey($Fixture.owned)
    try{Add-Check "$Label removes exact-owned Explorer command" ($null -eq $owned)}finally{if($owned){$owned.Dispose()}}
    $foreign=$registry.OpenSubKey($Fixture.foreign+'\command')
    try{Add-Check "$Label preserves foreign Explorer command" ($null -ne $foreign -and $foreign.GetValue('') -eq $Fixture.foreign_command)}finally{if($foreign){$foreign.Dispose()}}
    $extension=$registry.OpenSubKey('Software\Classes\.finalzero-receipt')
    try{Add-Check "$Label preserves reassigned file extension" ($null -ne $extension -and $extension.GetValue('') -eq $Fixture.foreign_progid)}finally{if($extension){$extension.Dispose()}}
    $scheduler=New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $folder=$scheduler.GetFolder('\')
    $daily=$null
    try{$daily=$folder.GetTask('FinalZeroDaily')}catch{}
    Add-Check "$Label preserves/removes Daily by exact executable ownership" (($null -eq $daily) -eq $Fixture.owned_task)
    $foreignTask=$folder.GetTask($Fixture.foreign_task)
    Add-Check "$Label preserves unrelated task" ($null -ne $foreignTask -and $foreignTask.Enabled -eq $false)
    # Retire only the known fixtures, after their preservation was proved.
    if($daily){$folder.DeleteTask('FinalZeroDaily',0)}
    $folder.DeleteTask($Fixture.foreign_task,0)
    $registry.DeleteSubKeyTree($Fixture.foreign,$false)
    $registry.DeleteSubKeyTree('Software\Classes\'+$Fixture.foreign_progid,$false)
    $extension=$registry.OpenSubKey('Software\Classes\.finalzero-receipt',$true)
    try{
        if($extension -and $extension.GetValue('') -eq $Fixture.foreign_progid){$extension.DeleteValue('')}
    }finally{if($extension){$extension.Dispose()}}
}

function Seed-HistoricalAssociationReassignment {
    $registry=[Microsoft.Win32.Registry]::CurrentUser
    $base='Software\Classes\FinalZeroReceipt'
    $extensionPath='Software\Classes\.finalzero-receipt'
    $command='"'+$env:SystemRoot+'\System32\cmd.exe" /c exit 0'
    $key=$registry.CreateSubKey($base)
    try{
        $key.SetValue('','Foreign acceptance receipt owner',[Microsoft.Win32.RegistryValueKind]::String)
        $key.SetValue('AcceptanceOwner',$manifest.run_id,[Microsoft.Win32.RegistryValueKind]::String)
        $key.SetValue('AcceptanceExpanded','%SystemRoot%\acceptance-fixture',[Microsoft.Win32.RegistryValueKind]::ExpandString)
    }finally{$key.Dispose()}
    $key=$registry.CreateSubKey($base+'\shell\open\command')
    try{$key.SetValue('',$command,[Microsoft.Win32.RegistryValueKind]::String)}finally{$key.Dispose()}
    $key=$registry.CreateSubKey($base+'\Acceptance\Nested')
    try{
        $key.SetValue('Number',[int]305419896,[Microsoft.Win32.RegistryValueKind]::DWord)
        $key.SetValue('Wide',[long]1099511627776,[Microsoft.Win32.RegistryValueKind]::QWord)
        $key.SetValue('Bytes',[byte[]]@(0,1,127,255),[Microsoft.Win32.RegistryValueKind]::Binary)
        $key.SetValue('Lines',[string[]]@('one','two words','%USERPROFILE%'),[Microsoft.Win32.RegistryValueKind]::MultiString)
    }finally{$key.Dispose()}
    $extension=$registry.CreateSubKey($extensionPath)
    try{
        $extension.SetValue('','FinalZeroReceipt',[Microsoft.Win32.RegistryValueKind]::String)
        $extension.SetValue('AcceptanceOwner',$manifest.run_id,[Microsoft.Win32.RegistryValueKind]::String)
    }finally{$extension.Dispose()}
    return @{base=$base;extension=$extensionPath;command=$command}
}

function Check-HistoricalAssociationReassignment([object]$Fixture,[string]$Label) {
    $registry=[Microsoft.Win32.Registry]::CurrentUser
    $base=$registry.OpenSubKey($Fixture.base)
    $extension=$registry.OpenSubKey($Fixture.extension)
    $command=$registry.OpenSubKey($Fixture.base+'\shell\open\command')
    $nested=$registry.OpenSubKey($Fixture.base+'\Acceptance\Nested')
    try{
        Add-Check "$Label preserves reassigned ProgID tree" ($null -ne $base -and $base.GetValue('AcceptanceOwner') -eq $manifest.run_id)
        Add-Check "$Label preserves reassigned extension tree" ($null -ne $extension -and $extension.GetValue('') -eq 'FinalZeroReceipt' -and $extension.GetValue('AcceptanceOwner') -eq $manifest.run_id)
        Add-Check "$Label preserves foreign open command" ($null -ne $command -and $command.GetValue('') -eq $Fixture.command)
        Add-Check "$Label preserves expanded-string type and raw value" (
            $base.GetValueKind('AcceptanceExpanded') -eq [Microsoft.Win32.RegistryValueKind]::ExpandString -and
            $base.GetValue('AcceptanceExpanded',$null,[Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames) -eq '%SystemRoot%\acceptance-fixture')
        Add-Check "$Label preserves nested typed values" ($null -ne $nested)
        Add-Check "$Label preserves DWORD" ($nested.GetValueKind('Number') -eq [Microsoft.Win32.RegistryValueKind]::DWord -and $nested.GetValue('Number') -eq 305419896)
        Add-Check "$Label preserves QWORD" ($nested.GetValueKind('Wide') -eq [Microsoft.Win32.RegistryValueKind]::QWord -and $nested.GetValue('Wide') -eq [long]1099511627776)
        Add-Check "$Label preserves binary" ($nested.GetValueKind('Bytes') -eq [Microsoft.Win32.RegistryValueKind]::Binary -and
            [Convert]::ToBase64String($nested.GetValue('Bytes')) -eq [Convert]::ToBase64String([byte[]]@(0,1,127,255)))
        Add-Check "$Label preserves multi-string" ($nested.GetValueKind('Lines') -eq [Microsoft.Win32.RegistryValueKind]::MultiString -and
            ($nested.GetValue('Lines') -join '|') -eq 'one|two words|%USERPROFILE%')
    }finally{
        foreach($key in @($base,$extension,$command,$nested)){if($key){$key.Dispose()}}
    }
    # The roots have just been verified as this run's generated foreign owner.
    # Remove only those fixture roots so the next install-mode case is clean.
    $registry.DeleteSubKeyTree($Fixture.base,$false)
    $registry.DeleteSubKeyTree($Fixture.extension,$false)
}

function Check-InstalledSurface([string]$Mode, [string]$AppDir, [string]$Label) {
    $exe = Join-Path $AppDir 'FinalZero.exe'
    Add-Check "$Label executable" (Test-Path -LiteralPath $exe -PathType Leaf) $exe
    Add-Check "$Label Qt runtime" (Test-Path -LiteralPath (Join-Path $AppDir '_internal\PySide6\Qt6Core.dll') -PathType Leaf)
    $hive = if ($Mode -eq 'current-user') { 'HKCU:' } else { 'HKLM:' }
    $uninstall = "$hive\Software\Microsoft\Windows\CurrentVersion\Uninstall\{8B1F1A1E-5C3D-4D2A-9F6B-3A7C42D91E06}_is1"
    if (-not (Test-Path -LiteralPath $uninstall)) {
        $uninstall = "$hive\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\{8B1F1A1E-5C3D-4D2A-9F6B-3A7C42D91E06}_is1"
    }
    Add-Check "$Label uninstall registration" (Test-Path -LiteralPath $uninstall) $uninstall
    $registration = Get-ItemProperty -LiteralPath $uninstall
    Add-Check "$Label registered location" ($registration.InstallLocation.TrimEnd('\') -eq $AppDir.TrimEnd('\')) $registration.InstallLocation
    Add-Check "$Label registered version" ($registration.DisplayVersion -eq $manifest.version) $registration.DisplayVersion
    $commandKey = "$hive\Software\Classes\FinalZeroReceipt\shell\open\command"
    Add-Check "$Label association exists" (Test-Path -LiteralPath $commandKey) $commandKey
    $command = (Get-Item -LiteralPath $commandKey).GetValue('')
    Add-Check "$Label association command" ($command -eq ('"' + $exe + '" --open-receipt "%1"')) $command
    $programs = if ($Mode -eq 'current-user') { [Environment]::GetFolderPath('Programs') } else { [Environment]::GetFolderPath('CommonPrograms') }
    $shortcut = Join-Path $programs 'Final Zero\Final Zero.lnk'
    Add-Check "$Label start-menu shortcut" (Test-Path -LiteralPath $shortcut -PathType Leaf) $shortcut
    $shell = New-Object -ComObject WScript.Shell
    try { $target = $shell.CreateShortcut($shortcut).TargetPath }
    finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell) }
    Add-Check "$Label shortcut target" ($target -eq $exe) $target
    $desktop = if ($Mode -eq 'current-user') { [Environment]::GetFolderPath('Desktop') } else { [Environment]::GetFolderPath('CommonDesktopDirectory') }
    Add-Check "$Label desktop shortcut" (Test-Path -LiteralPath (Join-Path $desktop 'Final Zero.lnk') -PathType Leaf)
    return @{exe=$exe; uninstall=$uninstall; shortcut=$shortcut; desktop=(Join-Path $desktop 'Final Zero.lnk'); association=$commandKey}
}

function Check-MonitorInstalledSurface([string]$Mode, [string]$AppDir, [string]$Label) {
    $exe = Join-Path $AppDir 'FoundryMonitor.exe'
    Add-Check "$Label executable" (Test-Path -LiteralPath $exe -PathType Leaf) $exe
    Add-Check "$Label Qt runtime" (Test-Path -LiteralPath (Join-Path $AppDir '_internal\PySide6\Qt6Core.dll') -PathType Leaf)
    $hive = if ($Mode -eq 'current-user') { 'HKCU:' } else { 'HKLM:' }
    $uninstall = "$hive\Software\Microsoft\Windows\CurrentVersion\Uninstall\{01F4AF79-6CB4-4E25-905B-512F22843128}_is1"
    if (-not (Test-Path -LiteralPath $uninstall)) {
        $uninstall = "$hive\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\{01F4AF79-6CB4-4E25-905B-512F22843128}_is1"
    }
    Add-Check "$Label uninstall registration" (Test-Path -LiteralPath $uninstall) $uninstall
    $registration = Get-ItemProperty -LiteralPath $uninstall
    Add-Check "$Label registered location" ($registration.InstallLocation.TrimEnd('\') -eq $AppDir.TrimEnd('\')) $registration.InstallLocation
    Add-Check "$Label registered version" ($registration.DisplayVersion -eq $manifest.monitor_version) $registration.DisplayVersion
    $programs = if ($Mode -eq 'current-user') { [Environment]::GetFolderPath('Programs') } else { [Environment]::GetFolderPath('CommonPrograms') }
    $shortcut = Join-Path $programs 'Foundry Monitor\Foundry Monitor.lnk'
    Add-Check "$Label start-menu shortcut" (Test-Path -LiteralPath $shortcut -PathType Leaf) $shortcut
    $shell = New-Object -ComObject WScript.Shell
    try { $target = $shell.CreateShortcut($shortcut).TargetPath }
    finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell) }
    Add-Check "$Label shortcut target" ($target -eq $exe) $target
    $desktop = if ($Mode -eq 'current-user') { [Environment]::GetFolderPath('Desktop') } else { [Environment]::GetFolderPath('CommonDesktopDirectory') }
    $desktopShortcut = Join-Path $desktop 'Foundry Monitor.lnk'
    Add-Check "$Label desktop shortcut" (Test-Path -LiteralPath $desktopShortcut -PathType Leaf)
    return @{exe=$exe;uninstall=$uninstall;shortcut=$shortcut;desktop=$desktopShortcut}
}

function Invoke-MonitorAcceptance([string]$Installer, [object]$FinalZeroPreserved, [string]$PreviousMonitorInstaller='') {
    $monitorProfile = Join-Path $env:LOCALAPPDATA 'FoundryMonitor'
    Add-Check 'Fresh guest has no existing Foundry Monitor profile' (-not (Test-Path -LiteralPath $monitorProfile)) $monitorProfile
    New-Item -ItemType Directory -Path $monitorProfile | Out-Null
    $actionHistory = Join-Path $monitorProfile 'actions.jsonl'
    $savedInspection = Join-Path $monitorProfile 'saved-inspection.txt'
    $entry = @{action='acceptance-preservation-fixture';run_id=$manifest.run_id;
        note='Synthetic retained history; this record does not execute any process action.'}
    [IO.File]::WriteAllText($actionHistory, (($entry | ConvertTo-Json -Compress) + [Environment]::NewLine), [Text.UTF8Encoding]::new($false))
    [IO.File]::WriteAllText($savedInspection, ('Synthetic saved inspection for ' + $manifest.run_id), [Text.UTF8Encoding]::new($false))
    $preferences = Join-Path $monitorProfile 'preferences.json'
    $settings = @{schema=1;tray_enabled=$true;close_to_tray=$false;interval_ms=2000;history_seconds=300;
        icons=@(@{mode='cpu';style='graph';primary='#6cb5eb';secondary='#efb45a'},
            @{mode='ram';style='number';primary='#d0a763';secondary='#66c8a4'},
            @{mode='disk';style='bars';primary='#91c89d';secondary='#f1bb75'},
            @{mode='network';style='graph';primary='#63c0db';secondary='#dc967c'},
            @{mode='gpu';style='graph';primary='#b99ee4';secondary='#80bca4'},
            @{mode='cpu_ram';style='bars';primary='#b9d186';secondary='#89bde6'});
        alerts=@{enabled=$false;cpu_threshold=95;ram_threshold=90;duration_seconds=15;cooldown_seconds=300}}
    [IO.File]::WriteAllText($preferences,($settings | ConvertTo-Json -Depth 6),[Text.UTF8Encoding]::new($false))
    $monitorPreserved = Get-PreservedHashes @($actionHistory,$savedInspection,$preferences)
    foreach ($mode in @('current-user', 'all-users')) {
        $label = "monitor $mode"
        $appDir = Join-Path $workRoot ("Foundry Monitor\$mode app")
        Invoke-Installer $Installer $mode $appDir "$label-install"
        $surface = Check-MonitorInstalledSurface $mode $appDir "$label install"
        Assert-Preserved $monitorPreserved "$label install"
        $normal = Start-OwnedProcess $surface.exe @() -Visible
        $title = Wait-Window $normal "$label normal launch" '^Foundry Monitor'
        Add-Check "$label normal native window" $true $title
        Check-BusyProtection $Installer $mode $appDir $normal "$label native" 'FoundryMonitor.exe'
        $busyUninstall = Start-OwnedProcess (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
            ('/LOG="' + (Join-Path $outputRoot "$label-busy-uninstall.log") + '"'))
        [void](Wait-Exit $busyUninstall "$label refuses busy uninstall" 45 @(1,2,3,4,5,6,7,8))
        $normal.Refresh()
        Add-Check "$label busy uninstall preserves running process" (-not $normal.HasExited)
        Close-IdleWindow $normal "$label normal window"
        Assert-Preserved $monitorPreserved "$label normal use and busy protection"
        Invoke-Installer $Installer $mode $appDir "$label-reinstall"
        [void](Check-MonitorInstalledSurface $mode $appDir "$label reinstall")
        Assert-Preserved $monitorPreserved "$label reinstall"
        $smokeReport = Join-Path $outputRoot ("monitor-$mode-packaged-smoke.json")
        $smoke = Start-OwnedProcess $surface.exe @('--smoke-test', ('"' + $smokeReport + '"'))
        [void](Wait-Exit $smoke "$label installed native process workflow" 90)
        $result = Get-Content -LiteralPath $smokeReport -Raw | ConvertFrom-Json
        Assert-MonitorSmokeReport $result
        Add-Check "$label installed native process workflow passed" ($result.ok -eq $true -and
            @($result.checks).Count -ge 6 -and @($result.checks | Where-Object { $_.passed -ne $true }).Count -eq 0) $result.scope
        Add-Check "$label native capture saved" (Test-Path -LiteralPath ([IO.Path]::ChangeExtension($smokeReport,'.png')) -PathType Leaf)
        Assert-Preserved $monitorPreserved "$label isolated smoke"
        if ($mode -eq 'all-users') {
            # Read/execute only for the inert LocalService fixture, scoped to
            # this disposable guest workspace and installed candidate.
            $serviceSid = [Security.Principal.SecurityIdentifier]::new('S-1-5-19')
            foreach ($path in @($workRoot,$appDir)) {
                $acl = Get-Acl -LiteralPath $path
                $rule = [Security.AccessControl.FileSystemAccessRule]::new($serviceSid,'ReadAndExecute',
                    [Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',
                    [Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow)
                $acl.AddAccessRule($rule)
                Set-Acl -LiteralPath $path -AclObject $acl
            }
            $serviceReport = Join-Path $workRoot 'monitor-system-report.json'
            $service = Start-OwnedProcess $surface.exe @('--windows-monitor-system-acceptance',('"'+$serviceReport+'"'))
            try { [void](Wait-Exit $service 'Monitor real service lifecycle and system inspection' 120) }
            finally {
                if (Test-Path -LiteralPath $serviceReport -PathType Leaf) {
                    Copy-Item -LiteralPath $serviceReport -Destination (Join-Path $outputRoot 'monitor-system-report.json')
                }
            }
            $serviceResult = Get-Content -LiteralPath $serviceReport -Raw | ConvertFrom-Json
            Add-Check 'Monitor real service lifecycle and system inspection' ($serviceResult.ok -eq $true -and
                @($serviceResult.checks).Count -ge 15 -and @($serviceResult.checks | Where-Object {$_.passed -ne $true}).Count -eq 0) $serviceResult.scope
            Add-Check 'Monitor service fixture removed after qualification' (@(Get-Service -Name 'FoundryMonitorAcceptance-*' -ErrorAction SilentlyContinue).Count -eq 0)
            $script:report.monitor_real_service_lifecycle_tested = $true
            $dumpReport = Join-Path $workRoot 'monitor-dump-report.json'
            $dump = Start-OwnedProcess $surface.exe @('--windows-monitor-dump-acceptance',('"'+$dumpReport+'"'))
            try { [void](Wait-Exit $dump 'Monitor owned-child diagnostic dump' 150) }
            finally {
                if (Test-Path -LiteralPath $dumpReport -PathType Leaf) {
                    Copy-Item -LiteralPath $dumpReport -Destination (Join-Path $outputRoot 'monitor-dump-report.json')
                }
            }
            $dumpResult = Get-Content -LiteralPath $dumpReport -Raw | ConvertFrom-Json
            Add-Check 'Monitor owned-child diagnostic dump and cancellation' ($dumpResult.ok -eq $true -and
                @($dumpResult.checks).Count -ge 16 -and @($dumpResult.checks | Where-Object {$_.passed -ne $true}).Count -eq 0) $dumpResult.scope
            $script:report.monitor_real_dump_tested = $true
            $handlesReport = Join-Path $workRoot 'monitor-handles-report.json'
            $handles = Start-OwnedProcess $surface.exe @('--windows-monitor-handle-acceptance',('"'+$handlesReport+'"'))
            try { [void](Wait-Exit $handles 'Monitor global file handle finder' 90) }
            finally {
                if (Test-Path -LiteralPath $handlesReport -PathType Leaf) {
                    Copy-Item -LiteralPath $handlesReport -Destination (Join-Path $outputRoot 'monitor-handles-report.json')
                }
            }
            $handlesResult = Get-Content -LiteralPath $handlesReport -Raw | ConvertFrom-Json
            Add-Check 'Monitor global file handle finder' ($handlesResult.ok -eq $true -and
                @($handlesResult.checks).Count -ge 12 -and @($handlesResult.checks | Where-Object {$_.passed -ne $true}).Count -eq 0) $handlesResult.scope
            $script:report.monitor_global_handles_tested = $true
            $runtimeReport = Join-Path $workRoot 'monitor-runtime-report.json'
            $runtime = Start-OwnedProcess $surface.exe @('--windows-monitor-runtime-acceptance',('"'+$runtimeReport+'"')) -Visible
            try { [void](Wait-Exit $runtime 'Monitor native runtime and six tray instruments' 240) }
            finally {
                if (Test-Path -LiteralPath $runtimeReport -PathType Leaf) {
                    Copy-Item -LiteralPath $runtimeReport -Destination (Join-Path $outputRoot 'monitor-runtime-report.json')
                }
                $runtimeCapture = [IO.Path]::ChangeExtension($runtimeReport, '.png')
                if (Test-Path -LiteralPath $runtimeCapture -PathType Leaf) {
                    Copy-Item -LiteralPath $runtimeCapture -Destination (Join-Path $outputRoot 'monitor-runtime-performance.png')
                }
            }
            $runtimeResult = Get-Content -LiteralPath $runtimeReport -Raw | ConvertFrom-Json
            Add-Check 'Monitor native runtime and six tray instruments' ($runtimeResult.ok -eq $true -and
                @($runtimeResult.checks).Count -ge 27 -and @($runtimeResult.checks | Where-Object {$_.passed -ne $true}).Count -eq 0) $runtimeResult.scope
            $script:report.monitor_native_runtime_tested = $true
            Assert-Preserved $monitorPreserved "$label isolated real-service qualification"
        }
        $uninstallLog = Join-Path $outputRoot "$label-uninstall.log"
        $remove = Start-OwnedProcess (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
            ('/LOG="' + $uninstallLog + '"'))
        [void](Wait-Exit $remove "$label uninstall" 90)
        Wait-UninstallCompletion $uninstallLog "$label uninstall"
        Assert-Preserved $monitorPreserved "$label uninstall"
        Add-Check "$label removes executable" (-not (Test-Path -LiteralPath $surface.exe))
        Add-Check "$label removes uninstall registration" (-not (Test-Path -LiteralPath $surface.uninstall))
        Add-Check "$label removes start-menu shortcut" (-not (Test-Path -LiteralPath $surface.shortcut))
        Add-Check "$label removes desktop shortcut" (-not (Test-Path -LiteralPath $surface.desktop))
        if ($PreviousMonitorInstaller) {
            Invoke-Installer $PreviousMonitorInstaller $mode $appDir "$label-prior-install"
            $oldRegistration = Get-ItemProperty -LiteralPath $surface.uninstall
            Add-Check "$label genuine prior version registered" ($oldRegistration.DisplayVersion -eq $manifest.previous_monitor_version) $oldRegistration.DisplayVersion
            Assert-Preserved $monitorPreserved "$label prior install"
            $old = Start-OwnedProcess $surface.exe @() -Visible
            [void](Wait-Window $old "$label prior application launch" '^Foundry Monitor')
            Check-BusyProtection $Installer $mode $appDir $old "$label prior" 'FoundryMonitor.exe'
            Close-IdleWindow $old "$label prior window"
            Invoke-Installer $Installer $mode $appDir "$label-genuine-upgrade"
            [void](Check-MonitorInstalledSurface $mode $appDir "$label genuine upgrade")
            Assert-Preserved $monitorPreserved "$label genuine upgrade"
            $upgraded = Start-OwnedProcess $surface.exe @() -Visible
            [void](Wait-Window $upgraded "$label genuine upgraded launch" '^Foundry Monitor')
            Close-IdleWindow $upgraded "$label genuine upgraded window"
            Assert-Preserved $monitorPreserved "$label genuine upgraded launch"
            $upgradeSmoke = Join-Path $outputRoot ("monitor-$mode-upgraded-smoke.json")
            $smoke = Start-OwnedProcess $surface.exe @('--smoke-test',('"'+$upgradeSmoke+'"'))
            [void](Wait-Exit $smoke "$label upgraded native workflow" 120)
            $upgradedResult = Get-Content -LiteralPath $upgradeSmoke -Raw | ConvertFrom-Json
            Assert-MonitorSmokeReport $upgradedResult
            Add-Check "$label upgraded native workflow passed" ($upgradedResult.ok -eq $true -and
                @($upgradedResult.checks | Where-Object {$_.passed -ne $true}).Count -eq 0)
            $uninstallLog = Join-Path $outputRoot "$label-upgrade-uninstall.log"
            $remove = Start-OwnedProcess (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="'+$uninstallLog+'"'))
            [void](Wait-Exit $remove "$label upgraded uninstall" 90)
            Wait-UninstallCompletion $uninstallLog "$label upgraded uninstall"
            Assert-Preserved $monitorPreserved "$label upgraded uninstall"
            Add-Check "$label upgraded uninstall removes application and registration" (-not (Test-Path -LiteralPath $surface.exe) -and -not (Test-Path -LiteralPath $surface.uninstall))
            Add-Check "$label upgraded uninstall removes shortcuts" (-not (Test-Path -LiteralPath $surface.shortcut) -and -not (Test-Path -LiteralPath $surface.desktop))
            $script:report.monitor_prior_release_upgrade_tested = $true
        }
        Assert-Preserved $FinalZeroPreserved "$label independent Final Zero profile custody"
    }
    $script:report.monitor_installer_tested = $true
}

function Invoke-StandardUserAcceptance([string]$Installer,[string]$MonitorInstaller='',[string]$PreviousMonitorInstaller='') {
    Write-ProgressReport 'preparing genuine standard-user acceptance'
    $standardRoot = Join-Path $workRoot 'StandardUser'
    $standardInput = Join-Path $standardRoot 'Input'
    $standardOutput = Join-Path $standardRoot 'Output'
    New-Item -ItemType Directory -Path $standardInput,$standardOutput -Force | Out-Null
    Copy-Item -LiteralPath $Installer -Destination (Join-Path $standardInput $manifest.installer)
    Copy-Item -LiteralPath (Join-Path $inputRoot 'windows_standard_user_acceptance.ps1') -Destination $standardInput
    Copy-Item -LiteralPath (Join-Path $inputRoot 'monitor_smoke_contract.ps1') -Destination $standardInput
    $username = 'CRQual' + $manifest.run_id.Substring(0,8)
    if (Get-LocalUser -Name $username -ErrorAction SilentlyContinue) { throw 'The disposable standard-user name already exists.' }
    $random = New-Object byte[] 24
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($random) } finally { $rng.Dispose() }
    $password = ConvertTo-SecureString ('Qa!' + [Convert]::ToBase64String($random)) -AsPlainText -Force
    # This generated, guest-only password is passed in memory and never logged.
    $user = New-LocalUser -Name $username -Password $password -AccountNeverExpires -PasswordNeverExpires -UserMayNotChangePassword
    $script:standardUserToRemove = $username
    $usersGroup = Get-LocalGroup -SID 'S-1-5-32-545'
    if (-not (Get-LocalGroupMember -Group $usersGroup | Where-Object { $_.SID -eq $user.SID })) {
        Add-LocalGroupMember -Group $usersGroup -Member $user
    }
    foreach ($pair in @(@($standardRoot,'ReadAndExecute'), @($standardOutput,'Modify'))) {
        $acl = Get-Acl -LiteralPath $pair[0]
        $rule = [Security.AccessControl.FileSystemAccessRule]::new($user.SID,$pair[1],
            [Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',
            [Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow)
        $acl.SetAccessRule($rule)
        Set-Acl -LiteralPath $pair[0] -AclObject $acl
    }
    $standardManifest = @{kind='final-zero-sandbox-standard-user';username=$username;sid=$user.SID.Value;
        run_id=$manifest.run_id;installer=$manifest.installer;sha256=$manifest.sha256;version=$manifest.version}
    if($MonitorInstaller){
        Copy-Item -LiteralPath $MonitorInstaller -Destination (Join-Path $standardInput $manifest.monitor_installer)
        $standardManifest.monitor_installer=$manifest.monitor_installer
        $standardManifest.monitor_sha256=$manifest.monitor_sha256
        $standardManifest.monitor_version=$manifest.monitor_version
    }
    if($PreviousMonitorInstaller){
        Copy-Item -LiteralPath $PreviousMonitorInstaller -Destination (Join-Path $standardInput $manifest.previous_monitor_installer)
        $standardManifest.previous_monitor_installer=$manifest.previous_monitor_installer
        $standardManifest.previous_monitor_sha256=$manifest.previous_monitor_sha256
        $standardManifest.previous_monitor_version=$manifest.previous_monitor_version
    }
    [IO.File]::WriteAllText((Join-Path $standardInput 'standard-manifest.json'),
        ($standardManifest | ConvertTo-Json),[Text.UTF8Encoding]::new($false))
    $credential = [Management.Automation.PSCredential]::new(($env:COMPUTERNAME+'\'+$username),$password)
    $childScript = Join-Path $standardInput 'windows_standard_user_acceptance.ps1'
    $child = Start-Process -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -ArgumentList @(
        '-NoProfile','-ExecutionPolicy','Bypass','-File',('"'+$childScript+'"')) -Credential $credential -LoadUserProfile `
        -WorkingDirectory $standardRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $standardOutput 'standard-user-bootstrap.log') `
        -RedirectStandardError (Join-Path $standardOutput 'standard-user-bootstrap-error.log')
    [void]$child.Handle
    $script:ownedProcesses.Add($child)
    $timeout=if($PreviousMonitorInstaller){660}elseif($MonitorInstaller){420}else{180}
    try { [void](Wait-Exit $child 'genuine non-administrator installation and use' $timeout) }
    finally {
        foreach ($file in @(Get-ChildItem -LiteralPath $standardOutput -File)) {
            Copy-Item -LiteralPath $file.FullName -Destination (Join-Path $outputRoot $file.Name)
        }
    }
    $standard = Get-Content -LiteralPath (Join-Path $standardOutput 'standard-user-report.json') -Raw | ConvertFrom-Json
    Add-Check 'Genuine standard-user token and workflows' ($standard.ok -eq $true -and $standard.elevated -eq $false) $standard.identity
    $script:report.standard_user_token_tested = $true
    if($MonitorInstaller){
        Add-Check 'Foundry Monitor genuine standard-user token and workflows' ($standard.ok -eq $true -and
            $standard.elevated -eq $false -and $standard.sid -eq $user.SID.Value -and
            $standard.monitor_standard_user_token_tested -eq $true) $standard.identity
        $script:report.monitor_standard_user_token_tested = $true
        if($PreviousMonitorInstaller){
            Add-Check 'Foundry Monitor genuine standard-user prior-release upgrade' ($standard.monitor_prior_release_upgrade_tested -eq $true)
            $script:report.monitor_standard_user_upgrade_tested = $true
        }
    }
}

try {
    $installer = Resolve-PinnedInput $manifest.installer $manifest.sha256
    $monitorInstaller = $null
    if ($manifest.PSObject.Properties.Name -contains 'monitor_installer' -and $manifest.monitor_installer) {
        if ($manifest.monitor_version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid Monitor installer version.' }
        $monitorInstaller = Resolve-PinnedInput $manifest.monitor_installer $manifest.monitor_sha256
    }
    $previous = $null
    $previousMonitor = $null
    if ($manifest.PSObject.Properties.Name -contains 'previous_monitor_installer' -and $manifest.previous_monitor_installer) {
        if (-not $monitorInstaller -or $manifest.previous_monitor_version -notmatch '^\d+\.\d+\.\d+$' -or
            $manifest.previous_monitor_version -eq $manifest.monitor_version) { throw 'Invalid Monitor upgrade baseline.' }
        $previousMonitor = Resolve-PinnedInput $manifest.previous_monitor_installer $manifest.previous_monitor_sha256
    }
    if ($manifest.PSObject.Properties.Name -contains 'previous_installer' -and $manifest.previous_installer) {
        $previous = Resolve-PinnedInput $manifest.previous_installer $manifest.previous_sha256
    }
    $profile = Join-Path $env:LOCALAPPDATA 'Final Zero'
    $config = Join-Path $profile 'cleanup_config.yaml'
    Add-Check 'Fresh guest has no existing Final Zero profile' (-not (Test-Path -LiteralPath $profile)) $profile
    $payloadRoot = Join-Path $workRoot 'User data kept through upgrade'
    $scan = Join-Path $payloadRoot 'Scan'
    $archive = Join-Path $payloadRoot 'Archive'
    New-Item -ItemType Directory -Path $scan,$archive -Force | Out-Null
    $preserved = $null
    foreach ($mode in @('current-user', 'all-users')) {
        $appDir = Join-Path $workRoot ("$mode app")
        Invoke-Installer $installer $mode $appDir "$mode-install"
        $surface = Check-InstalledSurface $mode $appDir "$mode install"
        $normal = Start-OwnedProcess $surface.exe @() -Visible
        $title = Wait-Window $normal "$mode normal launch"
        Add-Check "$mode normal native window" $true $title
        Add-Check "$mode creates or loads default profile" (Test-Path -LiteralPath $config -PathType Leaf) $config
        Check-BusyProtection $installer $mode $appDir $normal "$mode native"
        $busyUninstall = Start-OwnedProcess (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
            ('/LOG="' + (Join-Path $outputRoot "$mode-busy-uninstall.log") + '"'))
        [void](Wait-Exit $busyUninstall "$mode refuses busy uninstall" 45 @(1,2,3,4,5,6,7,8))
        $normal.Refresh()
        Add-Check "$mode busy uninstall preserves running process" (-not $normal.HasExited)
        Close-IdleWindow $normal "$mode normal window"
        if ($null -eq $preserved) {
            $defaultText = Get-Content -LiteralPath $config -Raw
            Add-Check 'Fresh defaults use current guest profile' ($defaultText -match [regex]::Escape($env:USERPROFILE))
            Add-Check 'Fresh defaults do not contain development owner profile' ($defaultText -notmatch 'C:\\Users\\KickA')
            Copy-Item -LiteralPath $config -Destination (Join-Path $outputRoot 'fresh-default-config.yaml')
            $history = Join-Path $profile 'cleanup_log.json'
            $receiptDir = Join-Path $profile 'receipts'
            New-Item -ItemType Directory -Path $receiptDir -Force | Out-Null
            $receipt = Join-Path $receiptDir 'receipt_acceptance.finalzero-receipt'
            $archived = Join-Path $archive 'retain-this-archive.zip'
            [IO.File]::WriteAllText($archived, 'archived bytes must survive installation changes', [Text.UTF8Encoding]::new($false))
            [IO.File]::WriteAllText((Join-Path $scan 'keep.txt'), 'unchecked user document', [Text.UTF8Encoding]::new($false))
            $settings = [ordered]@{paths=@($scan);archive_dir=$archive;log_file=$history;plan_file=(Join-Path $profile 'plan.json');
                dry_run=$true;age_days=@{temp=7;installers=30};size_threshold_mb=100;extensions_archive=@('.zip');
                exclude_patterns=@('*keep.txt');whitelist=@();desktop=@{close_to_tray=$false;tray_monitor=@{mode='logo'}};
                acceptance_sentinel=$manifest.run_id}
            [IO.File]::WriteAllText($config, ($settings | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))
            $entry = @{action='archived';src=(Join-Path $scan 'retain-this-archive.zip');dest=$archived;size=(Get-Item -LiteralPath $archived).Length;
                when='2026-01-01T12:00:00';reason='acceptance-fixture';kind='file';event_id=$manifest.run_id}
            [IO.File]::WriteAllText($history, (@{actions=@($entry)} | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
            [IO.File]::WriteAllText($receipt, "FINALZERO - RECEIPT`nDate: 2026-01-01 12:00:00`nItems moved: 1`nSpace moved: 47 B`nAcceptance record retained through upgrade.`n", [Text.UTF8Encoding]::new($false))
            $layout = Join-Path $profile 'desktop-layout.json'
            [IO.File]::WriteAllText($layout, '{"version":1,"panes":{"Programs":[700,260]}}', [Text.UTF8Encoding]::new($false))
            $preserved = Get-PreservedHashes @($config,$history,$receipt,$archived,(Join-Path $scan 'keep.txt'),$layout)
        } else {
            Assert-Preserved $preserved "$mode normal launch"
        }
        if ($mode -eq 'current-user') {
            $systemReport = Join-Path $workRoot 'system-report.json'
            $system = Start-OwnedProcess $surface.exe @('--windows-system-acceptance', ('"' + $systemReport + '"'))
            try { [void](Wait-Exit $system 'real Windows startup registry and scheduled-task lifecycle' 90) }
            finally {
                if (Test-Path -LiteralPath $systemReport -PathType Leaf) {
                    Copy-Item -LiteralPath $systemReport -Destination (Join-Path $outputRoot 'system-report.json')
                }
            }
            $systemResult = Get-Content -LiteralPath $systemReport -Raw | ConvertFrom-Json
            Add-Check 'Real Windows startup registry and scheduled-task lifecycle' ($systemResult.ok -eq $true) $systemResult.scope
            $script:report.real_scheduler_tested = $true
            Assert-Preserved $preserved 'Isolated real-system qualification'
            $programReport = Join-Path $workRoot 'program-queue-report.json'
            $programCheck = Start-OwnedProcess $surface.exe @('--windows-program-acceptance', ('"' + $programReport + '"'))
            try { [void](Wait-Exit $programCheck 'real Windows program-removal queue and child-process custody' 90) }
            finally {
                if (Test-Path -LiteralPath $programReport -PathType Leaf) {
                    Copy-Item -LiteralPath $programReport -Destination (Join-Path $outputRoot 'program-queue-report.json')
                }
            }
            $programResult = Get-Content -LiteralPath $programReport -Raw | ConvertFrom-Json
            Add-Check 'Real Windows program-removal queue and child-process custody' ($programResult.ok -eq $true) $programResult.scope
            $script:report.real_uninstaller_queue_tested = $true
            Assert-Preserved $preserved 'Isolated real-program qualification'
        }
        $viewer = Start-OwnedProcess $surface.exe @('--open-receipt', ('"' + $receipt + '"')) -Visible
        $receiptTitle = '^Final Zero receipt.*' + [regex]::Escape([IO.Path]::GetFileName($receipt)) + '$'
        [void](Wait-Window $viewer "$mode receipt viewer" $receiptTitle)
        Close-IdleWindow $viewer "$mode receipt viewer"
        Add-Check "$mode receipt viewer opens existing record" $true
        Invoke-Installer $installer $mode $appDir "$mode-reinstall"
        [void](Check-InstalledSurface $mode $appDir "$mode reinstall")
        Assert-Preserved $preserved "$mode reinstall"
        $again = Start-OwnedProcess $surface.exe @('--tab', 'archive') -Visible
        [void](Wait-Window $again "$mode upgraded launch")
        Close-IdleWindow $again "$mode upgraded launch"
        Assert-Preserved $preserved "$mode upgraded launch"
        $smokeReport = Join-Path $outputRoot ("$mode-packaged-smoke.json")
        $smoke = Start-OwnedProcess $surface.exe @('--smoke-test', ('"' + $smokeReport + '"'))
        [void](Wait-Exit $smoke "$mode packaged workflow" 90)
        $smokeResult = Get-Content -LiteralPath $smokeReport -Raw | ConvertFrom-Json
        Add-Check "$mode packaged workflow passed" ($smokeResult.ok -eq $true) $smokeResult.system_test_scope
        Add-Check "$mode packaged file counts" ($smokeResult.archived -eq 3 -and $smokeResult.restored -eq 3 -and $smokeResult.permanently_deleted -eq 1)
        $integrationFixtures=Seed-IntegrationFixtures $mode $surface.exe $config
        $uninstaller = Join-Path $appDir 'unins000.exe'
        $uninstallLog = Join-Path $outputRoot "$mode-uninstall.log"
        $remove = Start-OwnedProcess $uninstaller @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="' + $uninstallLog + '"'))
        [void](Wait-Exit $remove "$mode uninstall" 90)
        Wait-UninstallCompletion $uninstallLog "$mode uninstall"
        Assert-Preserved $preserved "$mode uninstall"
        Add-Check "$mode removes executable" (-not (Test-Path -LiteralPath $surface.exe))
        Add-Check "$mode removes uninstall registration" (-not (Test-Path -LiteralPath $surface.uninstall))
        Add-Check "$mode removes start-menu shortcut" (-not (Test-Path -LiteralPath $surface.shortcut))
        Add-Check "$mode removes desktop shortcut" (-not (Test-Path -LiteralPath $surface.desktop))
        Add-Check "$mode removes own receipt association" (-not (Test-Path -LiteralPath $surface.association))
        Check-IntegrationCleanup $integrationFixtures "$mode uninstall"
        if ($previous) {
            # Genuine historical installer first, with custody fixtures already
            # present before the upgrade. Do not relabel same-version reinstall.
            Invoke-Installer $previous $mode $appDir "$mode-prior-install"
            $oldRegistration = Get-ItemProperty -LiteralPath $surface.uninstall
            Add-Check "$mode genuine prior version registered" ($oldRegistration.DisplayVersion -eq $manifest.previous_version) $oldRegistration.DisplayVersion
            Assert-Preserved $preserved "$mode prior install"
            $old = Start-OwnedProcess $surface.exe @() -Visible
            [void](Wait-Window $old "$mode prior application launch")
            Check-BusyProtection $installer $mode $appDir $old "$mode legacy"
            Close-IdleWindow $old "$mode prior window"
            Invoke-Installer $installer $mode $appDir "$mode-genuine-upgrade"
            [void](Check-InstalledSurface $mode $appDir "$mode genuine upgrade")
            Assert-Preserved $preserved "$mode genuine upgrade"
            $upgraded = Start-OwnedProcess $surface.exe @('--tab','archive') -Visible
            [void](Wait-Window $upgraded "$mode genuine upgraded launch")
            Close-IdleWindow $upgraded "$mode genuine upgraded window"
            Assert-Preserved $preserved "$mode genuine upgraded launch"
            $script:report.prior_release_upgrade_tested = $true
            $historicalAssociationFixture=Seed-HistoricalAssociationReassignment
            $uninstallLog = Join-Path $outputRoot "$mode-upgrade-uninstall.log"
            $remove = Start-OwnedProcess (Join-Path $appDir 'unins000.exe') @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
                ('/LOG="' + $uninstallLog + '"'))
            [void](Wait-Exit $remove "$mode upgraded uninstall" 90)
            Wait-UninstallCompletion $uninstallLog "$mode upgraded uninstall"
            Assert-Preserved $preserved "$mode upgraded uninstall"
            Add-Check "$mode upgraded application removed" (-not (Test-Path -LiteralPath $surface.exe))
            Check-HistoricalAssociationReassignment $historicalAssociationFixture "$mode historical-upgrade uninstall"
            $script:report.historical_association_reassignment_tested=$true
        }
    }
    Invoke-StandardUserAcceptance $installer $monitorInstaller $previousMonitor
    if ($monitorInstaller) { Invoke-MonitorAcceptance $monitorInstaller $preserved $previousMonitor }
    $script:report.ok = $true
    Write-ProgressReport 'complete'
} catch {
    $script:report.error = $_.Exception.Message
    try { Capture-FailureDiagnostics } catch {}
    Write-ProgressReport 'failed'
} finally {
    foreach ($process in $script:ownedProcesses) {
        try {
            $process.Refresh()
            if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
        } catch {}
    }
    if ($script:standardUserToRemove) {
        try { Remove-LocalUser -Name $script:standardUserToRemove -ErrorAction Stop }
        catch {
            $script:checks.Add(@{name='Disposable standard-user cleanup';passed=$false;details=$_.Exception.Message})
            $script:report.ok=$false
            $script:report.error='The disposable standard-user account could not be removed after its tests.'
        }
    }
    $script:report.completed_utc = [DateTime]::UtcNow.ToString('o')
    $script:report.checks = @($script:checks.ToArray())
    [IO.File]::WriteAllText((Join-Path $outputRoot 'acceptance-report.json'), ($script:report | ConvertTo-Json -Depth 12), [Text.UTF8Encoding]::new($false))
}
if (-not $script:report.ok) { exit 1 }
