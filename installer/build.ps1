# Gera installer\out\EncaixeChapa-Setup-<versao>.exe (-teste no fim enquanto a EULA for rascunho)
# Requisitos so na maquina de quem gera: Inno Setup 6, Rust (cargo), Node.js (npx, para o Electron e o esbuild),
# .NET SDK 10 (conversor DWG), Python completo (py -3.14, de python.org) e o compilador C do Visual Studio
# (Build Tools, carga "Desenvolvimento para desktop com C++") para o Nuitka.
# Uso: powershell -ExecutionPolicy Bypass -File installer\build.ps1 [-Version 2.0.0] [-CertThumbprint <sha1 do certificado>]
param([string]$Version = "2.0.0", [string]$PythonVersion = "3.14", [string]$ElectronVersion = "44.7.2",
      [string]$CertThumbprint = "")
$ErrorActionPreference = "Stop"
# chave provisoria (zeros) aceitaria assinatura forjada: o build so sai com a chave publica real
if ((Get-Content (Join-Path (Split-Path $PSScriptRoot -Parent) "assinatura.py") -Raw) -match 'CHAVE_PUBLICA = "0{64}"') {
    throw "assinatura.py ainda tem a chave provisoria. Gere a chave com a ferramenta do emissor e cole a CHAVE_PUBLICA."
}
# EULA: o cliente aceita o texto na instalacao. Rascunho ou campo [EM ABERTO] ainda gera (fase de testes), mas o
# setup sai com "-teste" no nome para nao ir a cliente por engano. Quando o texto estiver revisado e preenchido,
# o nome volta ao normal sozinho.
$eula = Join-Path $PSScriptRoot "EULA.txt"
if (-not (Test-Path $eula)) { throw "installer\EULA.txt nao encontrado." }
$eulaTxt = Get-Content $eula -Raw -Encoding UTF8
$sufixo = ""
if ($eulaTxt -match '(?m)^\s*RASCUNHO' -or $eulaTxt -cmatch '\[[A-Z][^\]\r\n]{1,40}\]') {
    Write-Warning "installer\EULA.txt ainda e rascunho ou tem campo em aberto ([RAZAO SOCIAL], [CNPJ]...): instalador so para teste."
    $sufixo = "-teste"
}
$here = $PSScriptRoot
$root = Split-Path $here -Parent
$build = Join-Path $here "build"
$app = Join-Path $build "app"
$srv = Join-Path $app "servidor"

# 1) motor Rust atualizado
$cargo = Join-Path $env:USERPROFILE ".cargo\bin\cargo.exe"
if (-not (Test-Path $cargo)) { $cargo = (Get-Command cargo -ErrorAction Stop).Source }
Push-Location (Join-Path $root "motor")
& $cargo build --release
if ($LASTEXITCODE -ne 0) { throw "O motor Rust nao compilou." }
Pop-Location

# 2) servidor: pagina e motor
# local/ (modulos locais) nao entra nesta lista e nao vai no instalador; nenhum .py vai junto (o servidor sai compilado)
if (Test-Path $app) { Remove-Item $app -Recurse -Force }
New-Item -ItemType Directory -Force (Join-Path $srv "editor") | Out-Null
foreach ($f in "index.html", "README.md", "login-fonte.woff2", "piu-montserrat.woff") { Copy-Item (Join-Path $root $f) $srv }
# JS/CSS minificados so na copia do build (o repositorio fica como esta); a pagina vai para navegadores, entao
# isto so encurta o codigo, nao esconde. Mesmos arquivos que o server.py serve (app.js, geomopt e EDITOR_FILES).
$esbuild = "esbuild@0.28.2"
& npx -y $esbuild (Join-Path $root "app.js") --minify --charset=utf8 "--outfile=$(Join-Path $srv 'app.js')"
if ($LASTEXITCODE -ne 0) { throw "O esbuild falhou (app.js)." }
& npx -y $esbuild (Join-Path $root "tema.js") --minify --charset=utf8 "--outfile=$(Join-Path $srv 'tema.js')"
if ($LASTEXITCODE -ne 0) { throw "O esbuild falhou (tema.js)." }
& npx -y $esbuild (Join-Path $root "geomopt.js") (Join-Path $root "geomopt.worker.js") --minify --charset=utf8 "--outdir=$srv"
if ($LASTEXITCODE -ne 0) { throw "O esbuild falhou (geomopt)." }
$ed = Join-Path $root "editor"
& npx -y $esbuild (Join-Path $ed "editor.js") (Join-Path $ed "sketch.js") (Join-Path $ed "esboco.js") (Join-Path $ed "editor.css") `
    --minify --charset=utf8 "--outdir=$(Join-Path $srv 'editor')"
if ($LASTEXITCODE -ne 0) { throw "O esbuild falhou (editor)." }
Copy-Item (Join-Path $ed "esboco_bg.wasm") (Join-Path $srv "editor")
Copy-Item (Join-Path $root "motor\target\release\motor.exe") $srv

# conversor DWG proprio (ACadSharp): exe unico, sem precisar do .NET no cliente
$dotnet = (Get-Command dotnet -ErrorAction SilentlyContinue).Source
if (-not $dotnet) { $dotnet = Join-Path $env:ProgramFiles "dotnet\dotnet.exe" }
& $dotnet publish (Join-Path $root "tools\dwgconv") -c Release -r win-x64 --self-contained true `
    -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true `
    -o (Join-Path $build "dwgconv")
if ($LASTEXITCODE -ne 0) { throw "O conversor DWG nao compilou." }
Copy-Item (Join-Path $build "dwgconv\dwgconv.exe") $srv

# 3) servidor compilado com Nuitka (servidor\server.exe + dlls/pyd): nenhum .py legivel na pasta instalada
$venv = Join-Path $build "venv$($PythonVersion -replace '\.', '')"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) {
    & py "-$PythonVersion" -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Python $PythonVersion nao encontrado (instale de python.org; confira com py -0p)." }
}
# versoes fixas: o Nuitka 4.3.1 quebra ao compilar o _hull do geom.py (reversed()); 4.2.2 compila no Python 3.14
& $py -m pip install --disable-pip-version-check -q "nuitka==4.2.2" "cryptography==50.0.2"
if ($LASTEXITCODE -ne 0) { throw "pip install nuitka/cryptography falhou." }
# Modulos da raiz que o servidor importa: listados para o Nuitka nunca deixar um de fora.
$mods = "store", "engine", "geom", "eps", "backup", "assinatura", "licenca", "modpack", "usuarios", "login_page"
# Modulos personalizados (.py carregados na hora por importlib) usam o interpretador embutido no server.exe, mas so
# acham a stdlib que foi compilada junto. O Nuitka ja leva tudo o que o servidor importa (json, math, re, threading,
# time, pathlib, os, hashlib, zipfile...); esta lista soma o que um modulo de calculo/orcamento costuma usar.
# Troca: incluir a stdlib inteira (--include-package de cada pacote) deixaria o build lento e a pasta bem maior;
# um modulo que importe algo fora disto falha ao carregar (fica no log) e o nome entra aqui no proximo build.
$stdlib = "datetime", "decimal", "fractions", "statistics", "csv", "uuid", "base64", "zipfile", "dataclasses",
    "textwrap", "unicodedata", "calendar", "bisect", "heapq", "random", "copy",
    # modulo Fiscal: banco SQLite, leitura de XML, consultas por HTTPS e fila. zlib fica fora: no Windows e embutido na
    # python3X.dll (sempre vai junto) e o Nuitka nao o localiza como modulo a incluir.
    "sqlite3", "xml.etree.ElementTree", "xml.parsers.expat", "urllib.request", "ssl", "queue",
    "urllib.parse", "urllib.error", "collections", "functools", "typing", "struct"
$nuitka = Join-Path $build "nuitka"
$nargs = @("-m", "nuitka", "--standalone", "--assume-yes-for-downloads", "--windows-console-mode=disable",
    "--output-dir=$nuitka", "--product-name=Piu Core", "--file-description=Piu Core servidor",
    "--file-version=$Version", "--product-version=$Version")
$nargs += ($mods + $stdlib) | ForEach-Object { "--include-module=$_" }
& $py @nargs (Join-Path $root "server.py")
if ($LASTEXITCODE -ne 0) { throw "O Nuitka nao compilou o servidor." }
Copy-Item (Join-Path $nuitka "server.dist\*") $srv -Recurse
# trava: o banco dos modulos (e do backup) depende destes dois; sem eles o programa instalado nao abre o fiscal.db
foreach ($f in "_sqlite3.pyd", "sqlite3.dll") {
    if (-not (Get-ChildItem $srv -Recurse -File -Filter $f)) { throw "$f nao saiu no servidor compilado (SQLite)." }
}
# trava: nada de codigo-fonte, chave privada ou pasta de desenvolvimento no que vai para o cliente
$vazou = Get-ChildItem $srv -Recurse -File -Include *.py, *.pyc, *.key, cfchave* | Select-Object -First 5
if ($vazou -or (Test-Path (Join-Path $srv "local")) -or (Test-Path (Join-Path $srv "tests"))) {
    throw "Arquivo que nao pode ir para o cliente em servidor\: $($vazou.FullName -join ', ')"
}

# 4) icone e janela Electron (EncaixeChapa.exe com o icone do programa), codigo da janela dentro do app.asar
& $py (Join-Path $here "icone.py")
$electron = Join-Path $build "electron"
& npx -y "@electron/packager@20.3.0" (Join-Path $root "desktop") EncaixeChapa --platform=win32 --arch=x64 `
    "--electron-version=$ElectronVersion" "--icon=$(Join-Path $here 'icone.ico')" "--out=$electron" --overwrite --asar `
    "--app-version=$Version" "--win32metadata.ProductName=Encaixe Chapa" "--win32metadata.FileDescription=Encaixe Chapa"
if ($LASTEXITCODE -ne 0) { throw "O empacotamento do Electron falhou." }
# fuses: sem modo Node (ELECTRON_RUN_AS_NODE, NODE_OPTIONS, --inspect), so carrega o app.asar e confere o hash dele
# (o packager 20 grava o hash do app.asar no recurso do exe no Windows)
$exe = Join-Path $electron "EncaixeChapa-win32-x64\EncaixeChapa.exe"
& npx -y "@electron/fuses@2.1.3" write --app $exe RunAsNode=off EnableCookieEncryption=on `
    EnableNodeOptionsEnvironmentVariable=off EnableNodeCliInspectArguments=off `
    EnableEmbeddedAsarIntegrityValidation=on OnlyLoadAppFromAsar=on GrantFileProtocolExtraPrivileges=off
if ($LASTEXITCODE -ne 0) { throw "Gravar os fuses do Electron falhou." }
Copy-Item (Join-Path $electron "EncaixeChapa-win32-x64\*") $app -Recurse

# 5) assinatura de codigo (opcional): depois dos fuses, que mudam bytes do exe
function Sign-Files([string[]]$files) {
    if (-not $CertThumbprint) { return }
    & $script:signtool sign /sha1 $CertThumbprint /fd sha256 /tr http://timestamp.digicert.com /td sha256 $files
    if ($LASTEXITCODE -ne 0) { throw "O signtool falhou." }
}
if ($CertThumbprint) {
    $signtool = (Get-Command signtool -ErrorAction SilentlyContinue).Source
    if (-not $signtool) {
        $signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName | Select-Object -Last 1 -ExpandProperty FullName
    }
    if (-not $signtool) { throw "signtool.exe nao encontrado (Windows SDK)." }
    Sign-Files @((Join-Path $app "EncaixeChapa.exe"), (Join-Path $srv "server.exe"), (Join-Path $srv "motor.exe"), (Join-Path $srv "dwgconv.exe"))
} else {
    Write-Warning "Sem -CertThumbprint: executaveis e instalador saem sem assinatura (o Windows SmartScreen vai avisar)."
}

# 6) instalador
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 nao encontrado (winget install JRSoftware.InnoSetup)." }
& $iscc "/DAppVersion=$Version" "/DSufixo=$sufixo" (Join-Path $here "EncaixeChapa.iss")
if ($LASTEXITCODE -ne 0) { throw "O Inno Setup falhou." }
$setup = Join-Path $here "out\EncaixeChapa-Setup-$Version$sufixo.exe"
Sign-Files @($setup)
Get-Item $setup
