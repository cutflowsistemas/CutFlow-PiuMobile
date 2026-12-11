@echo off
rem Liga o Piu Core e abre no navegador. Feche esta janela para desligar.
cd /d "%~dp0"
title Piu Core - servidor (nao feche)

rem Liga os modulos de local\<nome>\ (producao, demandas, custos, indicadores).
set "NEST_LOCAL=1"

rem Modo hospedado (Cloudflare Tunnel): o dominio publico fica em local\hospedado.txt, uma linha (fora do Git).
rem Sem esse arquivo o Piu Core roda so local. O cloudflared e um servico do Windows.
set "NEST_HOSTS="
if exist "%~dp0local\hospedado.txt" (
  set /p NEST_HOSTS=<"%~dp0local\hospedado.txt"
)
if defined NEST_HOSTS (
  echo Modo hospedado: %NEST_HOSTS%
  sc query cloudflared 2>nul | find "RUNNING" >nul
  if errorlevel 1 (
    echo AVISO: o servico do tunel ^(cloudflared^) nao esta rodando.
    echo        Abra o PowerShell como administrador e rode: Start-Service Cloudflared
    echo        O Piu Core abre so na maquina ate o tunel subir.
  )
)

rem Python: prefere o lancador "py -3"; depois o Python da pasta do usuario; por ultimo "python" do PATH.
set "PY="
set "PYARG="
where py >nul 2>nul && set "PY=py" && set "PYARG=-3"
if not defined PY if exist "%LOCALAPPDATA%\Python\bin\python.exe" set "PY=%LOCALAPPDATA%\Python\bin\python.exe"
if not defined PY set "PY=python"
"%PY%" %PYARG% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 (
  echo ERRO: e preciso o Python 3.10 ou mais novo, e ele nao foi encontrado.
  echo Instale o Python em https://www.python.org/downloads/ e abra este arquivo de novo.
  pause
  exit /b 1
)

rem O motor Rust tem prioridade: se o Rust esta instalado, compila sempre (rapido quando nada mudou).
set "CARGO=%USERPROFILE%\.cargo\bin\cargo.exe"
if not exist "%CARGO%" set "CARGO="
if not defined CARGO for /f "delims=" %%c in ('where cargo 2^>nul') do if not defined CARGO set "CARGO=%%c"
if defined CARGO (
  echo Atualizando o motor Rust...
  pushd motor
  "%CARGO%" build --release
  if errorlevel 1 echo AVISO: o motor Rust nao compilou. Segue com o motor ja compilado, se houver.
  popd
)
if not exist "motor\target\release\motor.exe" echo AVISO: motor Rust nao encontrado. O encaixe no servidor vai falhar ate compilar.

start "" http://127.0.0.1:8080
"%PY%" %PYARG% server.py
echo.
echo O servidor parou. Veja a mensagem acima.
pause
