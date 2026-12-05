; Inno Setup script - builds installer\SkyblockTracker-Setup.exe
#define MyAppName "Skyblock Investment Tracker"
#define MyAppExe  "SkyblockTracker.exe"

[Setup]
AppId={{B7C2F2D4-6A1E-4C3B-9E55-5D2A8F0C7A11}
AppName={#MyAppName}
AppVersion=1.0.0
DefaultDirName={autopf}\SkyblockTracker
DefaultGroupName={#MyAppName}
OutputDir=installer
OutputBaseFilename=SkyblockTracker-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#MyAppExe}

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Files]
Source: "dist\SkyblockTracker\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
