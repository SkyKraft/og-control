; The Windows installer: dist\OG-Control-<version>-Setup.exe. Installs for this user alone, so
; it asks for no administrator rights. Run through scripts/build_windows.ps1, which sets Version.
#define AppName "OG Control"
; Its name up to 1.2.0: this installs over it, and clears it away
#define OldName "OG Kontrol"

[Setup]
AppId={{5C6F3E0A-8A5B-4C8E-9C0B-2F7B1E6D4A11}
AppName={#AppName}
AppVersion={#Version}
AppPublisher=Omee Ganatra
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=OG-Control-{#Version}-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
UsePreviousAppDir=no
UsePreviousGroup=no

[InstallDelete]
Type: filesandordirs; Name: "{localappdata}\Programs\{#OldName}"
Type: filesandordirs; Name: "{userprograms}\{#OldName}"

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"

[Registry]
; Start at Login, if it was on: gone with the app
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "{#AppName}"; ValueType: none; Flags: dontcreatekey uninsdeletevalue

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im ""{#AppName}.exe"""; Flags: runhidden; RunOnceId: "StopApp"
