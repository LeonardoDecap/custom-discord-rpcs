; language: Inno Setup 6, file: "Custom Discord RPCs.iss", target: Windows 10/11 x64
; Installer script for Custom Discord RPCs 1.1.0.
;
; Build steps:
;   1. Build the PyInstaller folder first: dist\Custom Discord RPCs\Custom Discord RPCs.exe
;   2. Compile this script with Inno Setup 6 (ISCC.exe "installer\Custom Discord RPCs.iss")
; Output: dist\Custom-Discord-RPCs-Setup-1.1.0.exe
;
; Per-user install by default (no administrator prompt). The uninstaller asks
; whether to keep user data in %LOCALAPPDATA%\Custom Discord RPCs.

#define MyAppName "Custom Discord RPCs"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "Custom Discord RPCs contributors"
#define MyAppExeName "Custom Discord RPCs.exe"
#define MyAppId "{{B0A03F9E-2D3C-4F7B-9A61-6C2A9F3E8D41}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppCopyright=MIT License
VersionInfoVersion=1.1.0.0
VersionInfoProductName={#MyAppName}
VersionInfoDescription=Custom Discord RPCs Setup
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=Custom-Discord-RPCs-Setup-{#MyAppVersion}
SetupIconFile=..\files\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked
Name: "startup"; Description: "Start {#MyAppName} when I sign in to Windows"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\Custom Discord RPCs\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Optional per-user sign-in entry. Same value the app writes from
; Settings > General > "Launch on Windows sign-in".
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
    ValueName: "{#MyAppName}"; ValueData: """{app}\{#MyAppExeName}"" --startup"; \
    Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM ""{#MyAppExeName}"" /F"; Flags: runhidden; RunOnceId: "StopRunningApp"

[Code]
function InitializeUninstall(): Boolean;
var
  DataDir: String;
  Answer: Integer;
begin
  Result := True;
  DataDir := ExpandConstant('{localappdata}\Custom Discord RPCs');
  // A silent uninstall (/SILENT or /VERYSILENT) never prompts and always keeps data.
  if DirExists(DataDir) and not UninstallSilent then
  begin
    Answer := MsgBox('Keep your presets, settings, logs, and pairing key?' + #13#10 +
      'Yes: keep the data folder for a future reinstall.' + #13#10 +
      'No: delete the local data folder.' + #13#10 + #13#10 + DataDir,
      mbConfirmation, MB_YESNO);
    if Answer = IDNO then
      DelTree(DataDir, True, True, True);
  end;
end;
