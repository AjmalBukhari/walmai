; Inno Setup script for the WalmAI desktop installer.
;
; The build script (scripts/build-desktop-exe.ps1) compiles this after
; PyInstaller produces build/exe/WalmAI/. It passes the version in:
;
;   ISCC.exe /DMyAppVersion=0.14.2 packaging\walmai-setup.iss
;
; Result: <repo>/releases/WalmAI-Setup-<version>.exe — installs to
; Program Files\WalmAI, adds Start-menu + desktop shortcuts, and can launch
; the app on finish.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

#define MyAppName "WalmAI"
#define MyAppPublisher "WalmAI"
#define MyAppExeName "WalmAI.exe"
#define SourceDir "..\build\exe\WalmAI"
#ifndef ReleasesDir
  #define ReleasesDir "..\releases"
#endif

[Setup]
; AppId stays stable across versions so upgrades replace in place.
AppId={{8F2A1C5E-4B3D-4A6F-9C1E-WALMAI0DESK1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir={#ReleasesDir}
OutputBaseFilename={#MyAppName}-Setup-{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Per-user install by default (no admin needed); user can choose all-users.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; The whole PyInstaller onedir bundle (exe + _internal).
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[InstallDelete]
Type: filesandordirs; Name: "{app}\*"

[UninstallDelete]
Type: filesandordirs; Name: "{%USERPROFILE}\.walmai"
Type: filesandordirs; Name: "{localappdata}\walmai-toolchain"
Type: filesandordirs; Name: "{localappdata}\WalmAI"
Type: filesandordirs; Name: "{app}"

[Code]
// WebView2 runtime check - pywebview renders the UI with Edge Chromium /
// WebView2. Windows 10/11 ship it, but older/trimmed installs may not have it.
// Soft warning only: the app still installs; it just may not show its window
// until the runtime is present.
const
  WEBVIEW2_KEY = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WEBVIEW2_KEY_WOW = 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    if not RegKeyExists(HKLM, WEBVIEW2_KEY_WOW) and
       not RegKeyExists(HKLM, WEBVIEW2_KEY) and
       not RegKeyExists(HKCU, WEBVIEW2_KEY) and
       not RegKeyExists(HKCU, WEBVIEW2_KEY_WOW) then
    begin
      MsgBox('The Microsoft Edge WebView2 Runtime was not detected.' #13#10 +
             'WalmAI needs it to display its window.' #13#10 +
             'Install it from: https://developer.microsoft.com/microsoft-edge/webview2/',
             mbInformation, MB_OK);
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // Remove autostart entry
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'WalmAI');
    // Remove WalmAI user data/config/state
    DelTree(ExpandConstant('{%USERPROFILE}\.walmai'), True, True, True);
    // Remove toolchain/cache folders created by WalmAI name
    DelTree(ExpandConstant('{localappdata}\walmai-toolchain'), True, True, True);
    DelTree(ExpandConstant('{localappdata}\WalmAI'), True, True, True);
    DelTree(ExpandConstant('{appdata}\WalmAI'), True, True, True);
  end;
end;