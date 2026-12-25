[Setup]
AppId=com.mdosuzhev.dictor
AppName=Dictor
AppVersion=0.2.2
DefaultDirName={localappdata}\Programs\Dictor
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir=.
OutputBaseFilename=Dictor-Windows-x64-Setup
UninstallDisplayIcon={app}\Dictor.exe
WizardStyle=modern
[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
[Files]
Source: "dist\Dictor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\Dictor"; Filename: "{app}\Dictor.exe"
[Run]
Filename: "{app}\Dictor.exe"; Description: "Запустить Dictor"; Flags: nowait postinstall skipifsilent
