; Data Room Indexer installer.
; Offline only. No application update check and no network address.

#define MyAppName "Data Room Indexer"
#define MyAppVersion "3.4.1"
#define MyAppPublisher "Data Room Indexer"
#define MyAppExeName "DataRoomIndexer.exe"

[Setup]
AppId={{8F3A1C2E-6B47-4E1A-9D55-2C7A0E4B91D3}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion=3.4.1.0
VersionInfoDescription=Local offline data-room indexer
DefaultDirName={localappdata}\Programs\DataRoomIndexer
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=DataRoomIndexerSetup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#MyAppExeName}
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
#if DirExists(AddBackslash(SourcePath) + "..\vendor\tesseract")
Source: "..\vendor\tesseract\*"; DestDir: "{app}\tesseract"; Flags: ignoreversion recursesubdirs createallsubdirs
#elif DirExists(AddBackslash(SourcePath) + "..\dist\tesseract")
Source: "..\dist\tesseract\*"; DestDir: "{app}\tesseract"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch Data Room Indexer"; Flags: nowait postinstall skipifsilent
