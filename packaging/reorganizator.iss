; Instalador Windows x64 do Reorganizator Pro (Inno Setup 6).
; Gerado por scripts/empacotar.ps1, que informa as definições abaixo.
; Instalação por usuário, sem elevação. O catálogo em %LOCALAPPDATA%\ReorganizatorPro
; pertence ao usuário e não é removido na desinstalação.

#ifndef Versao
  #error Informe /DVersao
#endif
#ifndef VersaoArquivo
  #error Informe /DVersaoArquivo
#endif
#ifndef Origem
  #error Informe /DOrigem com a pasta gerada pelo PyInstaller
#endif
#ifndef Saida
  #error Informe /DSaida
#endif

[Setup]
AppId={{0A1A70BB-36BB-4D89-8152-90201723959F}
AppName=Reorganizator Pro
AppVersion={#Versao}
AppVerName=Reorganizator Pro {#Versao}
VersionInfoVersion={#VersaoArquivo}
VersionInfoProductTextVersion={#Versao}
VersionInfoDescription=Instalador do Reorganizator Pro
DefaultDirName={autopf}\Reorganizator Pro
DefaultGroupName=Reorganizator Pro
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#Saida}
OutputBaseFilename=ReorganizatorPro-{#Versao}-instalador
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Reorganizator Pro
UninstallDisplayIcon={app}\reorganizator-interface.exe
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "Criar atalho na área de trabalho"; Flags: unchecked

[InstallDelete]
; Atualização: remove o runtime da versão anterior antes de copiar o novo.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\licencas"

[Files]
Source: "{#Origem}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Reorganizator Pro"; Filename: "{app}\reorganizator-interface.exe"; WorkingDir: "{app}"; AppUserModelID: "MyUbbe.ReorganizatorPro.Desktop"
Name: "{group}\Manual do Reorganizator Pro"; Filename: "{app}\Manual.html"
Name: "{group}\Licenças"; Filename: "{app}\licencas"
Name: "{autodesktop}\Reorganizator Pro"; Filename: "{app}\reorganizator-interface.exe"; WorkingDir: "{app}"; AppUserModelID: "MyUbbe.ReorganizatorPro.Desktop"; Tasks: atalho

[Run]
Filename: "{app}\reorganizator-interface.exe"; Description: "Abrir o Reorganizator Pro"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Manual.html"; Description: "Ler o manual"; Flags: shellexec nowait postinstall skipifsilent unchecked
