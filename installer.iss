; Inno Setup script for Final Zero
; Build with: build_installer.ps1 (or ISCC.exe installer.iss)
; Requires dist\FinalZero\FinalZero.exe (run build_exe.ps1 first)

#define AppName "Final Zero"
#ifndef AppVersion
#define AppVersion "1.2.0"
#endif
#define AppVersionFull AppVersion + ".0"
#define AppPublisher "The Proof Foundry"
#define AppExeName "FinalZero.exe"

[Setup]
AppId={{8B1F1A1E-5C3D-4D2A-9F6B-3A7C42D91E06}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://github.com/lazelife420-spec/cleanroom-windows
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=FinalZero-Setup-{#AppVersion}
SetupIconFile=assets\brand\final-zero-icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
; Preserve the historical 32-bit install identity so upgrades find the same
; directory/uninstall record. The application itself requires x64 support.
ArchitecturesAllowed=x64compatible
MinVersion=10.0
AppMutex=FinalZero.Desktop,Global\FinalZero.Desktop
CloseApplications=no
RestartApplications=no
ChangesAssociations=yes
UninstallDisplayIcon={app}\{#AppExeName}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription=Final Zero - archive-first cleanup with receipts
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersionFull}
VersionInfoVersion={#AppVersionFull}

[InstallDelete]
Type: files; Name: "{app}\_internal\proof-foundry-mark.ico"

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\FinalZero\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "register_task.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "run_scheduled.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Registry]
; Cleanup is performed by the checked helper below. Blind uninsdelete flags can
; remove an association that another Final Zero installation now owns.
Root: HKA; Subkey: "Software\Classes\.finalzero-receipt"; ValueType: string; ValueName: ""; ValueData: "FinalZeroReceipt"
Root: HKA; Subkey: "Software\Classes\.finalzero-receipt"; ValueType: string; ValueName: "Content Type"; ValueData: "application/x-finalzero-receipt"
Root: HKA; Subkey: "Software\Classes\FinalZeroReceipt"; ValueType: string; ValueName: ""; ValueData: "Final Zero Receipt"
Root: HKA; Subkey: "Software\Classes\FinalZeroReceipt\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExeName},0"
Root: HKA; Subkey: "Software\Classes\FinalZeroReceipt\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" --open-receipt ""%1"""

[Code]
type
  TReceiptGuid = record
    D1: LongWord;
    D2, D3: Word;
    D4: array[0..7] of Byte;
  end;

var
  ReceiptBackupDirectory: String;
  ReceiptBackupKeys: array[0..1] of String;
  ReceiptBackupFiles: array[0..1] of String;

function ReceiptCoCreateGuid(var Guid: TReceiptGuid): Longint;
  external 'CoCreateGuid@ole32.dll stdcall';
function ReceiptStringFromGUID2(var Guid: TReceiptGuid; Buffer: String; BufferMax: Integer): Integer;
  external 'StringFromGUID2@ole32.dll stdcall';

function NewReceiptBackupId(): String;
var
  Guid: TReceiptGuid;
  Buffer: String;
begin
  if ReceiptCoCreateGuid(Guid) <> 0 then
    RaiseException('Could not create a unique receipt-association recovery folder.');
  SetLength(Buffer, 39);
  if ReceiptStringFromGUID2(Guid, Buffer, 39) <> 39 then
    RaiseException('Could not name the receipt-association recovery folder.');
  Result := Copy(Buffer, 2, 36);
end;

procedure RunReceiptRegistryCommand(const Arguments: String);
var
  ResultCode: Integer;
begin
  if not Exec(ExpandConstant('{sys}\reg.exe'), Arguments, '', SW_HIDE,
      ewWaitUntilTerminated, ResultCode) then
    RaiseException('Could not run Windows registry backup/restore. Recovery folder: ' + ReceiptBackupDirectory);
  if ResultCode <> 0 then
    RaiseException('Windows registry backup/restore failed (code ' + IntToStr(ResultCode) + '). Recovery folder: ' + ReceiptBackupDirectory);
end;

procedure PreserveHistoricalReceiptAssociations();
var
  Index: Integer;
  RecoveryInstructions: String;
begin
  { v1.0.10 recorded unconditional recursive HKCU deletes in its uninstall log.
    The checked helper already removed only this installation's registrations.
    Preserve the exact two remaining keys before those historical records run. }
  ReceiptBackupKeys[0] := 'Software\Classes\.finalzero-receipt';
  ReceiptBackupKeys[1] := 'Software\Classes\FinalZeroReceipt';
  for Index := 0 to 1 do begin
    ReceiptBackupFiles[Index] := '';
    if RegKeyExists(HKCU, ReceiptBackupKeys[Index]) then begin
      if ReceiptBackupDirectory = '' then begin
        ReceiptBackupDirectory := ExpandConstant('{localappdata}\Final Zero\uninstall-association-backups\') + NewReceiptBackupId();
        if not ForceDirectories(ReceiptBackupDirectory) then
          RaiseException('Could not create receipt-association recovery folder. No application files were removed.');
        RecoveryInstructions := 'Final Zero saved only the remaining HKCU receipt-association keys after removing its own registrations.' + #13#10 +
          'These backups are retained if restoration fails or the registry changes concurrently.' + #13#10 +
          'The .reg files can be imported with Windows Registry Editor to recover the saved values. Review existing keys before importing.' + #13#10;
        if not SaveStringToFile(ReceiptBackupDirectory + '\RECOVERY.txt', RecoveryInstructions, False) then
          RaiseException('Could not write receipt-association recovery instructions. No application files were removed.');
      end;
      ReceiptBackupFiles[Index] := ReceiptBackupDirectory + '\receipt-' + IntToStr(Index) + '.reg';
      RunReceiptRegistryCommand('export "HKCU\' + ReceiptBackupKeys[Index] + '" "' + ReceiptBackupFiles[Index] + '" /y');
      if not FileExists(ReceiptBackupFiles[Index]) then
        RaiseException('Receipt-association backup was not created. No application files were removed.');
      Log('Preserved remaining receipt association: HKCU\' + ReceiptBackupKeys[Index]);
    end;
  end;
end;

procedure RestoreHistoricalReceiptAssociations();
var
  Index: Integer;
  VerificationFile, Failures: String;
begin
  if ReceiptBackupDirectory = '' then
    Exit;
  Failures := '';
  for Index := 0 to 1 do begin
    if ReceiptBackupFiles[Index] <> '' then begin
      try
        { Never replace a key another process created during uninstallation. }
        if not RegKeyExists(HKCU, ReceiptBackupKeys[Index]) then
          RunReceiptRegistryCommand('import "' + ReceiptBackupFiles[Index] + '"');
        VerificationFile := ReceiptBackupDirectory + '\verified-' + IntToStr(Index) + '.reg';
        RunReceiptRegistryCommand('export "HKCU\' + ReceiptBackupKeys[Index] + '" "' + VerificationFile + '" /y');
        if GetSHA256OfFile(VerificationFile) <> GetSHA256OfFile(ReceiptBackupFiles[Index]) then
          RaiseException('Receipt association differs from its saved copy. The current registry was preserved.');
        Log('Verified preserved receipt association: HKCU\' + ReceiptBackupKeys[Index]);
      except
        Failures := Failures + 'HKCU\' + ReceiptBackupKeys[Index] + ': ' + GetExceptionMessage + #13#10;
      end;
    end;
  end;
  if Failures <> '' then begin
    SaveStringToFile(ReceiptBackupDirectory + '\RESTORE-FAILED.txt', Failures, False);
    Log('Receipt-association recovery requires attention: ' + Failures);
    RaiseException('Final Zero was uninstalled, but a receipt association could not be verified. Current registry values were not overwritten. Recovery copies remain at ' + ReceiptBackupDirectory);
  end;
  { Delete only the known files in this invocation's unique recovery directory. }
  for Index := 0 to 1 do begin
    if ReceiptBackupFiles[Index] <> '' then begin
      DeleteFile(ReceiptBackupFiles[Index]);
      DeleteFile(ReceiptBackupDirectory + '\verified-' + IntToStr(Index) + '.reg');
    end;
  end;
  DeleteFile(ReceiptBackupDirectory + '\RECOVERY.txt');
  RemoveDir(ReceiptBackupDirectory);
end;

function LegacyProcessCheck(): String;
var
  Locator, Service, Processes, Process: Variant;
  Index: Integer;
  ImagePath, InstallPrefix: String;
begin
  Result := '';
  if not FileExists(ExpandConstant('{app}\FinalZero.exe')) and
     not FileExists(ExpandConstant('{app}\FinalZero.exe')) then
    Exit;
  InstallPrefix := AddBackslash(Lowercase(ExpandConstant('{app}')));
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\cimv2');
    Processes := Service.ExecQuery(
      'SELECT ExecutablePath FROM Win32_Process WHERE Name="FinalZero.exe" OR Name="FinalZero.exe"');
    for Index := 0 to Processes.Count - 1 do begin
      Process := Processes.ItemIndex(Index);
      if VarIsNull(Process.ExecutablePath) then
        ImagePath := ''
      else
        ImagePath := Lowercase(Process.ExecutablePath);
      if (ImagePath = '') or (Pos(InstallPrefix, ImagePath) = 1) then begin
        Result := 'Final Zero is running. Finish its current operation, then choose Quit from Final Zero before continuing. No process was stopped.';
        Exit;
      end;
    end;
  except
    Result := 'Setup could not verify whether the installed Final Zero is running. Close Final Zero and try again. No files have been replaced.';
    Log(Result + ' ' + GetExceptionMessage);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := LegacyProcessCheck();
end;

function InitializeUninstall(): Boolean;
var
  CheckError: String;
begin
  CheckError := LegacyProcessCheck();
  Result := CheckError = '';
  if not Result then
    SuppressibleMsgBox(CheckError, mbError, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
begin
  if CurUninstallStep = usPostUninstall then begin
    RestoreHistoricalReceiptAssociations();
    Exit;
  end;
  if CurUninstallStep <> usUninstall then
    Exit;
  if not Exec(ExpandConstant('{app}\{#AppExeName}'), '--unregister-installation',
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    RaiseException('Final Zero could not clean up its installed integrations. No application files were removed. Repair the installation and try again.');
  if ResultCode <> 0 then
    RaiseException('Final Zero could not remove every owned Explorer command or schedule. No application files were removed. See the local Final Zero uninstall-integrations.json and try again.');
  PreserveHistoricalReceiptAssociations();
end;
