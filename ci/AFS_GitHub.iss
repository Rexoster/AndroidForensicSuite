#ifndef AFSVersion
  #error AFSVersion required
#endif
[Setup]
AppId=AndroidForensicSuite.GitHub
AppName=Android Forensic Suite
AppVersion={#AFSVersion}
DefaultDirName={localappdata}\AndroidForensicSuite\desktop-github
DefaultGroupName=Android Forensic Suite
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
OutputBaseFilename=AndroidForensicSuite_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
UninstallDisplayIcon={app}\launcher\AFSLauncher.exe
[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"; Flags: unchecked
Name: "afsassoc"; Description: "Asociar proyectos .afsproj"; Flags: unchecked
[Files]
Source: "..\installer_payload\launcher\*"; DestDir: "{app}\launcher"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\installer_payload\versions\*"; DestDir: "{app}\versions"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\installer_payload\active.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "..\installer_payload\LICENSES.md"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{group}\Android Forensic Suite"; Filename: "{app}\launcher\AFSLauncher.exe"
Name: "{group}\Centro de dependencias"; Filename: "{app}\launcher\AFSLauncher.exe"; Parameters: "--dependencias"
Name: "{group}\Restaurar versión anterior"; Filename: "{app}\launcher\AFSLauncher.exe"; Parameters: "--previous"
Name: "{autodesktop}\Android Forensic Suite"; Filename: "{app}\launcher\AFSLauncher.exe"; Tasks: desktopicon
[Registry]
Root: HKCU; Subkey: "Software\Classes\.afsproj"; ValueType: string; ValueName: ""; ValueData: "AFS.Project"; Flags: uninsdeletevalue; Tasks: afsassoc
Root: HKCU; Subkey: "Software\Classes\AFS.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\launcher\AFSLauncher.exe"" ""%1"""; Tasks: afsassoc
[Run]
Filename: "{app}\launcher\AFSLauncher.exe"; Parameters: "--dependencias"; Description: "Abrir centro de dependencias e instalar herramientas faltantes"; Flags: postinstall nowait skipifsilent unchecked
