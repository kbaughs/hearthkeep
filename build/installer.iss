; Inno Setup script: builds Hearthkeep-Setup-<version>.exe
; iscc /DAppVersion=0.4.0 build\installer.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F2C9D41-3B8E-4C7A-9E15-8A0D4B7C2E63}
AppName=Hearthkeep
AppVersion={#AppVersion}
AppVerName=Hearthkeep {#AppVersion}
AppPublisher=Hearthkeep
AppPublisherURL=https://github.com/kbaughs/hearthkeep
AppSupportURL=https://github.com/kbaughs/hearthkeep/issues
; Installs just for the current user, so no admin prompt and updates can write next to it
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Hearthkeep
DisableProgramGroupPage=yes
DisableDirPage=auto
OutputDir=..\dist
OutputBaseFilename=Hearthkeep-Setup-{#AppVersion}
SetupIconFile=hearthkeep.ico
UninstallDisplayIcon={app}\Hearthkeep.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Put a Hearthkeep shortcut on my desktop"; GroupDescription: "Shortcuts:"

[InstallDelete]
; Clear out the previous version's program files (your mods and settings live elsewhere)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Hearthkeep\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Hearthkeep"; Filename: "{app}\Hearthkeep.exe"
Name: "{autodesktop}\Hearthkeep"; Filename: "{app}\Hearthkeep.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Hearthkeep.exe"; Description: "Open Hearthkeep"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Downloaded code updates. Your mods and Documents\Hearthkeep are never touched.
Type: filesandordirs; Name: "{localappdata}\Hearthkeep\code"
