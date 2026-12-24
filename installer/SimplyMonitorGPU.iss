; SimplyMonitorGPU - instalador do Windows
#define AppName "SimplyMonitorGPU"
; Fonte única da versão: version.py. O CI passa o valor em /DAppVersion=...
; O fallback abaixo só existe para compilar localmente e é conferido pelo
; tests/test_core.py, que falha se divergir de version.py.
#ifndef AppVersion
#  define AppVersion "1.0.13"
#endif
#define AppPublisher "brodrigos"
#define AppExe "monitorGPU.exe"

[Setup]
AppId={{B7C3F1B2-5E4D-4F0A-9C1E-6D2A7F8B3C11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://github.com/brodrigos/SimplyMonitorGPU
AppSupportURL=https://github.com/brodrigos/SimplyMonitorGPU/issues
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=Output
; Versão no nome do arquivo do release: SimplyMonitorGPU-Setup-1.0.3.exe
OutputBaseFilename=SimplyMonitorGPU-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
VersionInfoVersion={#AppVersion}.0

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "Iniciar com o Windows"; GroupDescription: "Opções:"
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Opções:"; Flags: unchecked

[Files]
Source: "..\dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"
Name: "{group}\Desinstalar {#AppName}"; Filename: "{uninstallexe}"; IconFilename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "Executar {#AppName}"; Flags: nowait postinstall skipifsilent
