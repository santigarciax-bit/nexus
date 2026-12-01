; Inno Setup script: builds NexAi-Setup.exe (a normal Windows installer with Start menu and desktop shortcuts and an uninstaller)
; Build:  ISCC /DAppVersion=2.3.0 installer\windows\nexai.iss     (expects dist\NexAi.exe from tools\build.py)
#define AppName "NexAi"
#ifndef AppVersion
  #define AppVersion "2.3.0"
#endif

[Setup]
AppId={{6B0C1D2E-4F5A-4B7C-9D8E-0A1B2C3D4E5F}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=NexAi
AppPublisherURL=https://santigarciax-bit.github.io/nexus/
AppSupportURL=https://santigarciax-bit.github.io/nexus/
DefaultDirName={autopf}\NexAi
DefaultGroupName=NexAi
DisableProgramGroupPage=yes
OutputDir=..\..\dist
OutputBaseFilename=NexAi-Setup
SetupIconFile=..\..\assets\icon.ico
UninstallDisplayIcon={app}\NexAi.exe
Compression=lzma2/fast
SolidCompression=no
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; installs for the current user by default: no administrator prompt
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\..\dist\NexAi.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\NexAi"; Filename: "{app}\NexAi.exe"; IconFilename: "{app}\NexAi.exe"
Name: "{group}\Uninstall NexAi"; Filename: "{uninstallexe}"
Name: "{autodesktop}\NexAi"; Filename: "{app}\NexAi.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NexAi.exe"; Description: "Start NexAi"; Flags: nowait postinstall skipifsilent
Filename: "https://ollama.com/download"; Description: "Open the Ollama download page (only needed for private, offline mode)"; Flags: shellexec postinstall skipifsilent unchecked
