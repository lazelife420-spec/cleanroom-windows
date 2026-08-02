; Inno Setup script for Cleanroom
; Build with: build_installer.ps1 (or ISCC.exe installer.iss)
; Requires dist\Cleanroom\Cleanroom.exe (run build_exe.ps1 first)

#define AppName "Cleanroom"
#define AppVersion "1.0.10"
#define AppVersionFull AppVersion + ".0"
#define AppPublisher "The Proof Foundry"
#define AppExeName "Cleanroom.exe"

[Setup]
AppId={{8B1F1A1E-5C3D-4D2A-9F6B-3A7C42D91E06}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://github.com/Z3r0DayZion-install/cleanroom-windows
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=Cleanroom-Setup-{#AppVersion}
SetupIconFile=assets\brand\cleanroom-icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\{#AppExeName}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription=Cleanroom - archive-first cleanup with receipts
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
Source: "dist\Cleanroom\{#AppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Cleanroom\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "register_task.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "run_scheduled.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Registry]
Root: HKCU; Subkey: "Software\Classes\.cleanroom-receipt"; ValueType: string; ValueName: ""; ValueData: "CleanroomReceipt"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\.cleanroom-receipt"; ValueType: string; ValueName: "Content Type"; ValueData: "application/x-cleanroom-receipt"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\CleanroomReceipt"; ValueType: string; ValueName: ""; ValueData: "Cleanroom Receipt"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\CleanroomReceipt\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExeName},0"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\CleanroomReceipt\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" --open-receipt ""%1"""; Flags: uninsdeletekey
