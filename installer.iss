; ╔══════════════════════════════════════════════════════════════╗
; ║  PixelBot Dashboard - Inno Setup Installer Script          ║
; ║  Erstellt einen professionellen Windows-Installer           ║
; ╚══════════════════════════════════════════════════════════════╝

#define MyAppName "PixelBot Dashboard"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "PixelBot"
#define MyAppExeName "PixelBot.exe"
#define MyAppURL "https://github.com/pixelbot"

[Setup]
; Eindeutige App-ID (NICHT aendern nach Veroeffentlichung!)
AppId={{A7F3B2C1-4D5E-6F78-9A0B-1C2D3E4F5A6B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Ausgabeverzeichnis fuer den fertigen Installer
OutputDir=dist
OutputBaseFilename=PixelBot_Setup_{#MyAppVersion}
; Icon fuer den Installer selbst
SetupIconFile=icon.ico
; Kompression
Compression=lzma2/ultra64
SolidCompression=yes
; Modernes Aussehen
WizardStyle=modern
WizardSizePercent=120
; Mindest-Windows-Version (Windows 10)
MinVersion=10.0
; Installer braucht Admin-Rechte fuer Program Files
PrivilegesRequired=admin
; Deinstallations-Icon
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
; Versions-Info im Installer
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Setup
VersionInfoProductName={#MyAppName}

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checked
Name: "quicklaunchicon"; Description: "{cm:CreateQuickLaunchIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked; OnlyBelowVersion: 6.1

[Files]
; Hauptprogramm
Source: "dist\PixelBot.exe"; DestDir: "{app}"; Flags: ignoreversion
; Design-Konfiguration
Source: "design.json"; DestDir: "{app}"; Flags: ignoreversion
; Icon
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Startmenue-Eintrag
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\icon.ico"
; Desktop-Shortcut (optional)
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon
; Deinstallieren im Startmenue
Name: "{group}\{#MyAppName} deinstallieren"; Filename: "{uninstallexe}"

[Run]
; Nach Installation starten (optional)
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Beim Deinstallieren auch Konfig-Dateien loeschen
Type: files; Name: "{app}\design.json"
Type: dirifempty; Name: "{app}"
