[Setup]
AppId=com.mdosuzhev.dictor
AppName=Dictor
AppVersion=0.2.6
DefaultDirName={localappdata}\Programs\Dictor
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir=.
OutputBaseFilename=Dictor-Windows-x64-Setup
UninstallDisplayIcon={app}\Dictor.exe
WizardStyle=modern
SetupIconFile=Dictor.ico
[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
[Dirs]
Name: "{app}\logs"
[Files]
Source: "dist\Dictor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "Dictor.ico"; DestDir: "{app}"; DestName: "Dictor-Speaker.ico"; Flags: ignoreversion
Source: "whisper\*"; DestDir: "{app}\whisper"; Flags: ignoreversion
Source: "WHISPER-LICENSE.txt"; DestDir: "{app}\whisper"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\Dictor"; Filename: "{app}\Dictor.exe"; IconFilename: "{app}\Dictor-Speaker.ico"; AppUserModelID: "com.mdosuzhev.dictor"
[Run]
Filename: "{app}\Dictor.exe"; Description: "Запустить Dictor"; Flags: nowait postinstall skipifsilent
