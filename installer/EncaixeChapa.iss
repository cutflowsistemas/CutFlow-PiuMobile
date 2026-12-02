; Instalador do Encaixe/Chapa (Inno Setup 6). Gere com installer\build.ps1, que monta build\app antes.
; Inclui a janela Electron, o servidor compilado (Nuitka), o motor Rust e o conversor DWG proprio (dwgconv, ACadSharp/MIT).
; Modulos personalizados e licenca sao opcionais e ficam fora do pacote: escolhidos na pagina do assistente (os
; .cfmod e um unico .cflic na mesma pasta do setup ja vem marcados) ou, em instalacao silenciosa, por
; /MODULO="C:\caminho\a.cfmod;C:\caminho\b.cfmod" /LICENCA="C:\caminho\licenca.cflic" (caminho completo).
; O ODA File Converter deixou de ser necessario; se o cliente ja o tiver, o programa usa como reserva.
; EULA.txt: pagina "Contrato de licenca" com aceite obrigatorio. Na instalacao silenciosa (/SILENT, /VERYSILENT)
; o Inno aceita sozinho: quem distribui assim precisa ter o aceite do cliente por outro meio.

#define AppName "Piu Core"
#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif
; Sufixo: build.ps1 passa "-teste" enquanto a EULA for rascunho
#ifndef Sufixo
  #define Sufixo ""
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
OutputBaseFilename=EncaixeChapa-Setup-{#AppVersion}{#Sufixo}
SetupIconFile=icone.ico
LicenseFile=EULA.txt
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
Source: "EULA.txt"; DestDir: "{app}"; Flags: ignoreversion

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
  ExtraPage: TWizardPage;
  Modulos: TNewListBox;
  Licenca: TNewEdit;

{ Põe o .cfmod na lista, sem repetir o mesmo nome de arquivo (iria para o mesmo lugar em pendentes\). }
procedure AddModulo(F: String);
var
  I: Integer;
begin
  F := Trim(F);
  if F = '' then Exit;
  for I := 0 to Modulos.Items.Count - 1 do
    if CompareText(ExtractFileName(Modulos.Items[I]), ExtractFileName(F)) = 0 then Exit;
  Modulos.Items.Add(F);
end;

{ Todo arquivo Mascara na pasta do instalador (pen drive com o setup e os pacotes juntos). }
function AoLado(Mascara: String; Lista: TStrings): Integer;
var
  R: TFindRec;
begin
  Result := 0;
  if FindFirst(ExpandConstant('{src}\') + Mascara, R) then
    try
      repeat
        if R.Attributes and FILE_ATTRIBUTE_DIRECTORY = 0 then begin
          Lista.Add(ExpandConstant('{src}\') + R.Name);
          Result := Result + 1;
        end;
      until not FindNext(R);
    finally
      FindClose(R);
    end;
end;

procedure AdicionarClick(Sender: TObject);
var
  Lista: TStringList;
  I: Integer;
begin
  Lista := TStringList.Create;
  try
    if GetOpenFileNameMulti('Módulos Piu Core', Lista, ExpandConstant('{src}'), 'Módulo Piu Core (*.cfmod)|*.cfmod', 'cfmod') then
      for I := 0 to Lista.Count - 1 do
        AddModulo(Lista[I]);
  finally
    Lista.Free;
  end;
end;

procedure RemoverClick(Sender: TObject);
begin
  if Modulos.ItemIndex >= 0 then
    Modulos.Items.Delete(Modulos.ItemIndex);
end;

procedure LicencaClick(Sender: TObject);
var
  F: String;
begin
  F := Licenca.Text;
  if GetOpenFileName('Licença Piu Core', F, ExpandConstant('{src}'), 'Licença Piu Core (*.cflic)|*.cflic', 'cflic') then
    Licenca.Text := F;
end;

procedure InitializeWizard;
var
  Txt: TNewStaticText;
  Btn: TNewButton;
  Lista: TStringList;
  Param: String;
  I: Integer;
begin
  ExtraPage := CreateCustomPage(wpSelectTasks, 'Módulos personalizados (opcional)',
    'Arquivos entregues só para a sua empresa.');

  Txt := TNewStaticText.Create(ExtraPage);
  Txt.Parent := ExtraPage.Surface;
  Txt.Width := ExtraPage.SurfaceWidth;
  Txt.WordWrap := True;
  Txt.Caption := 'Se recebeu módulos (.cfmod), adicione todos na lista. Os que estão na mesma pasta deste instalador já aparecem. ' +
    'Pode deixar em branco e carregar depois pelo programa, em Sistema.';

  Modulos := TNewListBox.Create(ExtraPage);
  Modulos.Parent := ExtraPage.Surface;
  Modulos.Top := Txt.Top + Txt.Height + ScaleY(8);
  Modulos.Width := ExtraPage.SurfaceWidth - ScaleX(96);
  Modulos.Height := ScaleY(110);

  Btn := TNewButton.Create(ExtraPage);
  Btn.Parent := ExtraPage.Surface;
  Btn.Caption := 'Adicionar…';
  Btn.Left := ExtraPage.SurfaceWidth - ScaleX(88);
  Btn.Top := Modulos.Top;
  Btn.Width := ScaleX(88);
  Btn.Height := ScaleY(23);
  Btn.OnClick := @AdicionarClick;

  Btn := TNewButton.Create(ExtraPage);
  Btn.Parent := ExtraPage.Surface;
  Btn.Caption := 'Remover';
  Btn.Left := ExtraPage.SurfaceWidth - ScaleX(88);
  Btn.Top := Modulos.Top + ScaleY(30);
  Btn.Width := ScaleX(88);
  Btn.Height := ScaleY(23);
  Btn.OnClick := @RemoverClick;

  Txt := TNewStaticText.Create(ExtraPage);
  Txt.Parent := ExtraPage.Surface;
  Txt.Top := Modulos.Top + Modulos.Height + ScaleY(14);
  Txt.Caption := 'Licença (.cflic):';

  Licenca := TNewEdit.Create(ExtraPage);
  Licenca.Parent := ExtraPage.Surface;
  Licenca.Top := Txt.Top + Txt.Height + ScaleY(4);
  Licenca.Width := ExtraPage.SurfaceWidth - ScaleX(96);

  Btn := TNewButton.Create(ExtraPage);
  Btn.Parent := ExtraPage.Surface;
  Btn.Caption := 'Procurar…';
  Btn.Left := ExtraPage.SurfaceWidth - ScaleX(88);
  Btn.Top := Licenca.Top - ScaleY(1);
  Btn.Width := ScaleX(88);
  Btn.Height := ScaleY(23);
  Btn.OnClick := @LicencaClick;

  { /MODULO="a.cfmod;b.cfmod" na instalação silenciosa, mais os .cfmod ao lado do setup }
  Param := ExpandConstant('{param:MODULO}') + ';';
  while Pos(';', Param) > 0 do begin
    AddModulo(Copy(Param, 1, Pos(';', Param) - 1));
    Delete(Param, 1, Pos(';', Param));
  end;
  Lista := TStringList.Create;
  try
    AoLado('*.cfmod', Lista);
    for I := 0 to Lista.Count - 1 do
      AddModulo(Lista[I]);
    Licenca.Text := ExpandConstant('{param:LICENCA}');
    Lista.Clear;
    if (Licenca.Text = '') and (AoLado('*.cflic', Lista) = 1) then   { mais de uma: não adivinha qual }
      Licenca.Text := Lista[0];
  finally
    Lista.Free;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  I: Integer;
begin
  Result := True;
  if CurPageID <> ExtraPage.ID then Exit;
  for I := 0 to Modulos.Items.Count - 1 do
    if not FileExists(Modulos.Items[I]) then begin
      MsgBox('Arquivo não encontrado: ' + Modulos.Items[I], mbError, MB_OK);
      Result := False;
      Exit;
    end;
  if (Trim(Licenca.Text) <> '') and not FileExists(Trim(Licenca.Text)) then begin
    MsgBox('Arquivo não encontrado: ' + Licenca.Text, mbError, MB_OK);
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
  I: Integer;
begin
  if CurStep <> ssPostInstall then Exit;
  Dados := ExpandConstant('{localappdata}\EncaixeChapa');
  { o servidor verifica (assinatura e licença) e extrai os pacotes de pendentes\ na partida }
  for I := 0 to Modulos.Items.Count - 1 do
    CopiarExtra(Modulos.Items[I], Dados + '\modulos\pendentes', ExtractFileName(Modulos.Items[I]));
  CopiarExtra(Licenca.Text, Dados, 'licenca.cflic');
end;
