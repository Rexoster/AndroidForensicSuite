; Proyecto de compilación para revisión independiente. No publicar sin pruebas y firma.
; No third-party forensic engines are bundled. Keep the component notices from the build.
[Setup]
AppId=AndroidForensicSuite
AppName=Android Forensic Suite
AppVersion=0.39
DefaultDirName={localappdata}\AndroidForensicSuite\desktop
DefaultGroupName=Android Forensic Suite
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist-installer
OutputBaseFilename=AndroidForensicSuite_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
SignTool=AFSApprovedSigner
SignedUninstaller=yes
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
UninstallDisplayIcon={app}\AndroidForensicSuite.exe
[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"; Flags: unchecked
Name: "afsassoc"; Description: "Abrir proyectos .afsproj con Android Forensic Suite"; Flags: unchecked
[Files]
Source: "dist\AndroidForensicSuite\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "*.py"; DestDir: "{app}\asistente"; Flags: ignoreversion
Source: "*.md"; DestDir: "{app}\asistente"; Flags: ignoreversion
Source: "*.ps1"; DestDir: "{app}\asistente"; Flags: ignoreversion
Source: "*.iss"; DestDir: "{app}\asistente"; Flags: ignoreversion
Source: "RESULTADOS_PRUEBAS.txt"; DestDir: "{app}\asistente"; Flags: ignoreversion
Source: "tests\*"; DestDir: "{app}\asistente\tests"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "demo\*"; DestDir: "{app}\asistente\demo"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\Android Forensic Suite"; Filename: "{app}\AndroidForensicSuite.exe"
Name: "{group}\Centro de dependencias"; Filename: "{app}\AndroidForensicSuite.exe"; Parameters: "--dependencias"; WorkingDir: "{app}"
Name: "{autodesktop}\Android Forensic Suite"; Filename: "{app}\AndroidForensicSuite.exe"; Tasks: desktopicon
[Registry]
Root: HKCU; Subkey: "Software\Classes\.afsproj"; ValueType: string; ValueName: ""; ValueData: "AFS.Project"; Flags: uninsdeletevalue; Tasks: afsassoc
Root: HKCU; Subkey: "Software\Classes\AFS.Project"; ValueType: string; ValueName: ""; ValueData: "Proyecto Android Forensic Suite"; Flags: uninsdeletekey; Tasks: afsassoc
Root: HKCU; Subkey: "Software\Classes\AFS.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\AndroidForensicSuite.exe"" ""%1"""; Tasks: afsassoc
; No se ejecuta automáticamente tras instalar.
