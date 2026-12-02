; Inno Setup script for Bregma.
;
; Turns the PyInstaller folder into one Bregma-Setup-x64.exe that installs
; the app, puts it in the Start menu and optionally on the desktop, and
; registers an uninstaller - rather than handing people a zip with a loose
; executable and an _internal folder beside it.
;
; Built in CI; to build locally, install Inno Setup 6 and run:
;     iscc installers\bregma.iss

#define AppName    "Bregma"
; CI overrides this with the tag being built: iscc /DAppVersion=1.2.6 ...
#ifndef AppVersion
  #define AppVersion "1.2.5"
#endif
#define AppExe     "Bregma.exe"

[Setup]
AppId={{8C2A6E2F-6C4F-4B5A-9F0E-7B3D2A1C9E51}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Gergely Szarka
AppPublisherURL=https://jerjely.github.io/
AppSupportURL=https://github.com/jerjely/Bregma
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; per-user by default, so a lab machine does not demand an admin password
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=.
; the site matches /windows.*\.exe$/i to show a download button
OutputBaseFilename=Bregma-Windows-x64-Setup
SetupIconFile=..\assets\bregma.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; \
  GroupDescription: "Additional shortcuts:"

[Files]
Source: "..\dist\Bregma\*"; DestDir: "{app}"; \
  Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; \
  Flags: nowait postinstall skipifsilent
