; language: Inno Setup 6, file: "Discord RPCs.iss", target: Windows 10/11 x64
; Installer script for Discord RPCs 1.3.1.
;
; Build steps:
;   1. Build the PyInstaller folder first: dist\Discord RPCs\Discord RPCs.exe
;   2. Compile this script with Inno Setup 6 (ISCC.exe "installer\Discord RPCs.iss")
; Output: dist\Discord-RPCs-Setup-1.3.1.exe
;
; Per-user install by default (no administrator prompt). The uninstaller asks
; whether to keep user data in %LOCALAPPDATA%\Custom Discord RPCs.

#define MyAppName "Discord RPCs"
#define MyAppVersion "1.3.1"
#define MyAppPublisher "Discord RPCs contributors"
#define MyAppExeName "Discord RPCs.exe"
#define MyStartupValueName "Custom Discord RPCs"
#define MyAppId "{{B0A03F9E-2D3C-4F7B-9A61-6C2A9F3E8D41}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppCopyright=MIT License
VersionInfoVersion=1.3.1.0
VersionInfoProductName={#MyAppName}
VersionInfoDescription=Discord RPCs Setup
DefaultDirName={autopf}\Custom Discord RPCs
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=Discord-RPCs-Setup-{#MyAppVersion}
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
Source: "..\dist\Discord RPCs\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[InstallDelete]
Type: files; Name: "{group}\Custom Discord RPCs.lnk"
Type: files; Name: "{group}\Uninstall Custom Discord RPCs.lnk"
Type: files; Name: "{autodesktop}\Custom Discord RPCs.lnk"
Type: files; Name: "{commonprograms}\Custom Discord RPCs\Custom Discord RPCs.lnk"
Type: files; Name: "{commonprograms}\Custom Discord RPCs\Uninstall Custom Discord RPCs.lnk"
Type: files; Name: "{commondesktop}\Custom Discord RPCs.lnk"

[Registry]
; Optional per-user sign-in entry. Same value the app writes from
; Settings > General > "Launch on Windows sign-in".
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
    ValueName: "{#MyStartupValueName}"; ValueData: """{app}\{#MyAppExeName}"" --startup"; \
    Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM ""{#MyAppExeName}"" /F"; Flags: runhidden; RunOnceId: "StopRunningApp"
Filename: "{sys}\taskkill.exe"; Parameters: "/IM ""Custom Discord RPCs.exe"" /F"; Flags: runhidden; RunOnceId: "StopLegacyApp"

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

procedure CurStepChanged(CurStep: TSetupStep);
var
  StartupCommand: String;
begin
  if CurStep = ssPostInstall then
  begin
    DeleteFile(ExpandConstant('{app}\Custom Discord RPCs.exe'));
    if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run',
      '{#MyStartupValueName}', StartupCommand) and
      (Pos('Custom Discord RPCs.exe', StartupCommand) > 0) then
    begin
      RegWriteStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run',
        '{#MyStartupValueName}', '"' + ExpandConstant('{app}\{#MyAppExeName}') + '" --startup');
    end;
  end;
end;
