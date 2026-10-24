; Instalador do Encaixe/Chapa (Inno Setup 6). Gere com installer\build.ps1, que monta build\app antes.
; Inclui a janela Electron, o servidor compilado (Nuitka), o motor Rust e o conversor DWG proprio (dwgconv, ACadSharp/MIT).
; Modulo personalizado e licenca sao opcionais e ficam fora do pacote: escolhidos na pagina do assistente ou,
; em instalacao silenciosa, por /MODULO="C:\caminho\cliente.cfmod" /LICENCA="C:\caminho\licenca.cflic" (caminho completo).
; O ODA File Converter deixou de ser necessario; se o cliente ja o tiver, o programa usa como reserva.

#define AppName "CutFlow"
#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif

[Setup]
AppId={{6E1B7C52-3F0A-4D8E-9B2C-5A7D1E4F8C30}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Encaixe Chapa
DefaultDirName={localappdata}\Programs\EncaixeChapa
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=out
OutputBaseFilename=EncaixeChapa-Setup-{#AppVersion}
SetupIconFile=icone.ico
UninstallDisplayIcon={app}\EncaixeChapa.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"

[Files]
Source: "build\app\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
; atalhos do nome antigo (Encaixe Chapa); AppId, pasta e exe continuam os mesmos para atualizar sem perder dados
Type: files; Name: "{autoprograms}\Encaixe Chapa.lnk"
Type: files; Name: "{autodesktop}\Encaixe Chapa.lnk"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\EncaixeChapa.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\EncaixeChapa.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\EncaixeChapa.exe"; WorkingDir: "{app}"; Description: "Abrir o {#AppName} agora"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\servidor\__pycache__"

[Code]
var
  ExtraPage: TInputFileWizardPage;

procedure InitializeWizard;
begin
  ExtraPage := CreateInputFilePage(wpSelectTasks, 'Módulo personalizado (opcional)',
    'Arquivos entregues só para a sua empresa.',
    'Se recebeu um módulo (.cfmod) ou uma licença (.cflic), escolha abaixo. Pode deixar em branco e carregar depois pelo programa, em Presets.');
  ExtraPage.Add('Módulo (.cfmod):', 'Módulo CutFlow (*.cfmod)|*.cfmod', '.cfmod');
  ExtraPage.Add('Licença (.cflic):', 'Licença CutFlow (*.cflic)|*.cflic', '.cflic');
  ExtraPage.Values[0] := ExpandConstant('{param:MODULO}');
  ExtraPage.Values[1] := ExpandConstant('{param:LICENCA}');
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  I: Integer;
begin
  Result := True;
  if CurPageID = ExtraPage.ID then
    for I := 0 to 1 do
      if (Trim(ExtraPage.Values[I]) <> '') and not FileExists(Trim(ExtraPage.Values[I])) then begin
        MsgBox('Arquivo não encontrado: ' + ExtraPage.Values[I], mbError, MB_OK);
        Result := False;
      end;
end;

{ Copia o arquivo escolhido para a pasta de dados do usuário (a mesma do programa: %LOCALAPPDATA%\EncaixeChapa). }
procedure CopiarExtra(Src, DestDir, DestName: String);
begin
  Src := Trim(Src);
  if Src = '' then Exit;
  if not FileExists(Src) then begin
    SuppressibleMsgBox('Arquivo não encontrado, não foi copiado: ' + Src, mbError, MB_OK, IDOK);
    Exit;
  end;
  if not ForceDirectories(DestDir) or not CopyFile(Src, AddBackslash(DestDir) + DestName, False) then
    SuppressibleMsgBox('Não foi possível copiar ' + Src + ' para ' + DestDir, mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Dados: String;
begin
  if CurStep <> ssPostInstall then Exit;
  Dados := ExpandConstant('{localappdata}\EncaixeChapa');
  { o servidor verifica (assinatura e licença) e extrai os pacotes de pendentes\ na partida }
  CopiarExtra(ExtraPage.Values[0], Dados + '\modulos\pendentes', ExtractFileName(Trim(ExtraPage.Values[0])));
  CopiarExtra(ExtraPage.Values[1], Dados, 'licenca.cflic');
end;
