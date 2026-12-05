; Inno Setup script — builds installer\SkyblockTracker-Setup.exe from dist\SkyblockTracker\
; The release workflow passes the version: ISCC.exe /DAppVersion=2.1.0 installer.iss
#ifndef AppVersion
  #define AppVersion "2.1.0"
#endif
#define MyAppName "Skyblock Investment Tracker"
#define MyAppExe  "SkyblockTracker.exe"

[Setup]
AppId={{B7C2F2D4-6A1E-4C3B-9E55-5D2A8F0C7A11}
AppName={#MyAppName}
AppVersion={#AppVersion}
AppVerName={#MyAppName} {#AppVersion}
AppPublisher=OmnickHitman
AppPublisherURL=https://github.com/OmnickHitman/skyblock-investment-tracker
DefaultDirName={autopf}\SkyblockTracker
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=installer
OutputBaseFilename=SkyblockTracker-Setup
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Installs for the current user only, so no admin prompt is needed.
PrivilegesRequired=lowest
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "dist\SkyblockTracker\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
; old files from a previous version are removed before copying the new ones
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Open {#MyAppName} now"; Flags: nowait postinstall skipifsilent
