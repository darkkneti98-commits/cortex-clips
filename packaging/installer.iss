; Instalador do Cortex Clips (Inno Setup 6). Montado no GitHub Actions: ver .github/workflows/release.yml
; Instala por usuário (sem pedir administrador) em %LOCALAPPDATA%\Programs\Cortex Clips,
; porque o app guarda banco, vídeos e logs na própria pasta.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{DB99FF5D-F3C3-4A52-8710-5BAF184DB2CC}
AppName=Cortex Clips
AppVersion={#AppVersion}
AppPublisher=Cortex Clips
AppPublisherURL=https://github.com/darkkneti98-commits/cortex-clips
AppSupportURL=https://github.com/darkkneti98-commits/cortex-clips/issues
DefaultDirName={localappdata}\Programs\Cortex Clips
DefaultGroupName=Cortex Clips
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist-installer
OutputBaseFilename=CortexClips-Setup-{#AppVersion}
SetupIconFile=cortex.ico
UninstallDisplayIcon={app}\cortex.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Cortex Clips"; Filename: "{app}\Cortex Clips.bat"; WorkingDir: "{app}"; IconFilename: "{app}\cortex.ico"
Name: "{group}\Desinstalar Cortex Clips"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Cortex Clips"; Filename: "{app}\Cortex Clips.bat"; WorkingDir: "{app}"; IconFilename: "{app}\cortex.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\Cortex Clips.bat"; WorkingDir: "{app}"; Description: "Abrir o Cortex Clips agora"; Flags: postinstall nowait skipifsilent shellexec

[UninstallDelete]
; remove só o que o programa gera e pode ser recriado; seus vídeos e o banco (pasta storage) ficam,
; para não apagar o trabalho de ninguém por acidente
Type: filesandordirs; Name: "{app}\python\Lib\site-packages\__pycache__"
Type: filesandordirs; Name: "{app}\logs"
