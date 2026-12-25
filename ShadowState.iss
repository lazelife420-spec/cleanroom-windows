; Shadow State Windows Process & System Inspector installer (The Proof Foundry)
#define AppName "Shadow State"
#ifndef AppVersion
#define AppVersion "0.3.2"
#endif

[Setup]
AppId={{9B78B451-2D62-4C10-8A7B-9A5C4F00E812}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=The Proof Foundry
DefaultDirName={autopf}\ShadowState
DefaultGroupName=Shadow State
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=ShadowState-Setup-{#AppVersion}
SetupIconFile=assets\brand\shadow-state-icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
MinVersion=10.0
AppMutex=ShadowState.Desktop,Global\ShadowState.Desktop,FoundryMonitor.Desktop,Global\FoundryMonitor.Desktop
CloseApplications=no
RestartApplications=no
UninstallDisplayIcon={app}\ShadowState.exe
VersionInfoCompany=The Proof Foundry
VersionInfoDescription=Shadow State · Windows Process & System Inspector
VersionInfoProductName=Shadow State
VersionInfoProductVersion={#AppVersion}.0
VersionInfoVersion={#AppVersion}.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\ShadowState\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\ShadowState.exe"; IconFilename: "{app}\_internal\assets\brand\shadow-state-icon.ico"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\ShadowState.exe"; IconFilename: "{app}\_internal\assets\brand\shadow-state-icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\ShadowState.exe"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
