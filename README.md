<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/marca/svg/cutflow-horizontal.svg">
  <img alt="CutFlow" src="docs/marca/svg/cutflow-horizontal-claro.svg" width="380">
</picture>

### Encaixe de peças em chapa (nesting) para a estrutura de estofados

Importe os desenhos, organize por produto e planejamento, deixe o motor distribuir tudo nas chapas<br>
e exporte os arquivos prontos para a máquina de corte.

[![Testes](https://github.com/cutflowsistemas/CutFlow/actions/workflows/test.yml/badge.svg)](https://github.com/cutflowsistemas/CutFlow/actions/workflows/test.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Rust](https://img.shields.io/badge/motor-Rust-000000?logo=rust&logoColor=white)
![JavaScript](https://img.shields.io/badge/interface-HTML%20%2B%20JS%20puro-F7DF1E?logo=javascript&logoColor=black)
![Windows](https://img.shields.io/badge/instalador-Windows-0078D6?logo=windows&logoColor=white)
![Formatos](https://img.shields.io/badge/formatos-DXF%20%C2%B7%20DWG%20%C2%B7%20SVG%20%C2%B7%20EPS%20%C2%B7%20PDF-38bdf8)

[Recursos](#-recursos) ·
[Telas](#️-telas) ·
[Como rodar](#-como-rodar) ·
[Como usar](#-como-usar) ·
[Arquitetura](#️-arquitetura) ·
[Segurança](#-segurança) ·
[Testes](#-testes) ·
[Limitações](#️-limitações-conhecidas)

<br>

<img src="docs/img/encaixe.png" alt="Tela de encaixe do CutFlow com duas chapas preenchidas pelas peças de três produtos" width="900">

</div>

---

## ✨ Recursos

<table>
<tr>
<td width="50%" valign="top">

<img src="docs/marca/svg/modulo-produtos.svg" width="40" align="left" alt="">

**Produtos**<br>
Base de produtos com as peças importadas (DXF, DWG, CDR e SVG, com SPLINE e ELLIPSE). Cada peça tem quantidade, giro, espelhamento, material, espessura, espaço entre peças e margem próprios. Linhas abertas entram como **piques**, agrupados à peça a que pertencem.

</td>
<td width="50%" valign="top">

<img src="docs/marca/svg/modulo-planejamento.svg" width="40" align="left" alt="">

**Planejamento**<br>
Junta produtos e quantidades por lote (ex.: `PLANEJAMENTO-LOTE1010`), com cliente, OP, entrega, status e uma cor por produto. Pode encaixar na ordem da lista e manter as peças de cada produto juntas.

</td>
</tr>
<tr>
<td valign="top">

<img src="docs/marca/svg/modulo-encaixar.svg" width="40" align="left" alt="">

**Encaixe**<br>
Rotação livre ou em passos, espelhamento, preenchimento de furos. Roda no servidor em vários núcleos (motor Rust), de 10 s a 2 h, com prévia ao vivo e botão para parar e ficar com o melhor até ali. No ajuste manual, a roda gira a peça e o botão do meio arrasta a vista.

</td>
<td valign="top">

<img src="docs/marca/svg/modulo-exportar.svg" width="40" align="left" alt="">

**Exportação**<br>
EPS, DXF, DWG e SVG, mais relatório em PDF. Nome padrão `NN-<espessura>MM-<material>-<planejamento>`. O EPS só é baixado se a releitura bater com o desenho (desvio de até 0,01 mm). A prévia do PDF mostra folhas A4 de verdade, com navegação e zoom.

</td>
</tr>
<tr>
<td valign="top">

<img src="docs/marca/svg/modulo-editor.svg" width="40" align="left" alt="">

**Editor de Peças** <sub>em desenvolvimento</sub><br>
Esboço paramétrico 2D com solver próprio em WebAssembly: cotas, relações, spline, padrão linear, espelho, equações e variantes do produto.

</td>
<td valign="top">

<img src="docs/marca/svg/modulo-presets.svg" width="40" align="left" alt="">

**Presets e Sistema**<br>
Presets: chapas, materiais e espessuras padrão. Sistema: acesso por outros aparelhos da rede local com PIN (vários ao mesmo tempo sem conflito), backup, módulos, licença e **tema de cor** (Padrão, Lima, Âmbar, Rubi, Violeta, Esmeralda e Claro), que vale em todos os módulos.

</td>
</tr>
</table>

**E também:** importação com revisão (peças, material, espessura e avisos de cada arquivo; camadas `REBAIXO_x` e `FURO_x` viram rebaixo e furo cego) · [otimizador de geometria](#-otimizador-de-geometria) que enxuga os nós do desenho sem mudar a peça · detecção de duplicados por SHA-256 · relatório PDF que economiza tinta (fundo branco, peças só com contorno e espessura de linha à escolha) · encaixe salvo no planejamento com toda a configuração usada · histórico de importações, alterações e exportações · gravação atômica com backup diário · layout responsivo para desktop, tablet e celular.

---

## 🖼️ Telas

<table>
<tr>
<td width="50%"><img src="docs/img/produtos.png" alt="Lista de produtos"><p align="center"><sub><b>Produtos</b>: base de produtos com contagem de peças e unidades</sub></p></td>
<td width="50%"><img src="docs/img/importar-revisao.png" alt="Revisão de importação"><p align="center"><sub><b>Importação com revisão</b>: material e espessura de cada arquivo</sub></p></td>
</tr>
<tr>
<td><img src="docs/img/produto.png" alt="Peças de um produto"><p align="center"><sub><b>Peças do produto</b>: quantidade, giro, espaço e margem por peça</sub></p></td>
<td><img src="docs/img/planejamento.png" alt="Planejamento"><p align="center"><sub><b>Planejamento</b>: produtos, quantidades, ordem e cores</sub></p></td>
</tr>
<tr>
<td><img src="docs/img/exportar.png" alt="Exportação"><p align="center"><sub><b>Exportar</b>: EPS, DXF, DWG, SVG e relatório PDF</sub></p></td>
<td><img src="docs/img/editor.png" alt="Editor de Peças"><p align="center"><sub><b>Editor de Peças</b>: esboço paramétrico 2D</sub></p></td>
</tr>
</table>

<p align="center">
  <img src="docs/img/celular-planejamento.png" alt="Planejamento no celular" width="230">
  &nbsp;&nbsp;
  <img src="docs/img/celular-encaixe.png" alt="Encaixe no celular" width="230">
  <br><sub><b>No celular</b>: mesma aplicação, navegação pela barra inferior</sub>
</p>

---

## 🚀 Como rodar

### Instalador para Windows (usuário final)

Execute `EncaixeChapa-Setup-<versão>.exe`. O programa abre na própria janela, sem console nem navegador, e não precisa de Python, Rust nem permissão de administrador. Ele é instalado em `%LOCALAPPDATA%\Programs\EncaixeChapa` e os dados ficam em `%LOCALAPPDATA%\EncaixeChapa\data`, que a desinstalação não apaga.

### A partir do código-fonte

Requisito: **Python 3.10 ou mais novo**. O servidor usa só a biblioteca padrão e a página é HTML e JavaScript puros, sem `npm install`.

```bash
python server.py
```

Abra http://127.0.0.1:8080. No Windows, basta dar dois cliques em `iniciar.bat`, que liga o servidor e abre o navegador.

### Motor de encaixe (obrigatório)

O encaixe é feito pelo motor em Rust: sem ele o servidor sobe, mas o encaixe falha avisando. Com o [Rust](https://rustup.rs) instalado:

```bash
cd motor
cargo build --release
```

O servidor encontra o executável sozinho em `motor/target/release/` e avisa no início se não achou. Um executável mais velho que `motor/src/main.rs` é ignorado: recompile depois de mexer no motor.

<details>
<summary><b>DWG: conversor próprio e ODA de reserva</b></summary>

<br>

DWG é lido e gravado pelo conversor próprio `tools/dwgconv` (C#, ACadSharp, licença MIT). Ele lê DWG do R14 ao 2018+ e grava DWG 2004. Para compilar (.NET SDK 10):

```bash
cd tools/dwgconv
dotnet build -c Release
```

O [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter), se estiver instalado, vira reserva: é usado quando o conversor próprio não consegue ler (DWG anterior ao R14). DXF e SVG não dependem de nenhum dos dois.

**CDR (CorelDRAW)**: o mesmo conversor (`dwgconv cdr-to-dxf`) pede ao CorelDRAW instalado no computador do servidor, por automação e sem abrir janela, a geometria de cada forma em milímetros (retas viram LWPOLYLINE, curvas viram SPLINE). Grupos e PowerClip entram; textos são ignorados com aviso e imagens são descartadas. Sem CorelDRAW na máquina, salve como DXF no Corel.

</details>

<details>
<summary><b>Variáveis de ambiente</b></summary>

<br>

| Variável | Para que serve |
|---|---|
| `NEST_DATA` | Pasta onde os dados são gravados (padrão: `data/`) |
| `NEST_WORKERS` | Número de núcleos usados no encaixe (padrão: todos) |
| `NEST_MOTOR` | Caminho do motor compilado, se não estiver em `motor/target/release/` |
| `NEST_DWGCONV` | Caminho do conversor DWG próprio, se não estiver ao lado do programa nem em `tools/dwgconv/bin/Release` |
| `ODA_FILE_CONVERTER` | Caminho do ODA File Converter (reserva), se não estiver no local padrão |
| `NEST_LOCAL` | `1` liga os módulos locais de `local/<nome>/` |

</details>

<details>
<summary><b>Gerar o instalador</b></summary>

<br>

`installer\build.ps1` gera `installer\out\EncaixeChapa-Setup-<versão>.exe` com a janela do programa (Electron), o Python portátil (python.org), o motor Rust e o conversor DWG compilado em arquivo único (sem .NET no cliente). A janela liga o servidor escondido e o desliga ao fechar (`desktop/main.js`).

```powershell
powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Version 2.1.1
```

Precisa do Inno Setup 6 (`winget install JRSoftware.InnoSetup`), do Rust e do Node.js (o `npx` baixa o Electron).

</details>

---

## 🧭 Como usar

1. **Produtos**: crie o produto e importe as peças; ajuste quantidade, giro, espelhamento, espaço e margem de cada peça.
2. **Planejamento**: crie um planejamento, adicione os produtos, defina quantidades, ordem e cores e clique em **Enviar para o encaixe**.
3. **Encaixar**: confira a medida das chapas e a configuração, clique em **Encaixar** e depois em **Salvar encaixe** (fica guardado no planejamento).
4. **Exportar**: gere EPS, DXF, DWG ou SVG, ou o relatório em PDF. Exemplo de nome: `01-18MM-MDF-PLANEJAMENTO-LOTE1010.eps`. Antes de baixar o PDF dá para ver a prévia em folhas A4, escolher quantas chapas cabem por página e marcar **peças só com contorno**, que economiza tinta na impressão.

---

## 🏗️ Arquitetura

```mermaid
flowchart LR
    UI["Página<br/>index.html + app.js"] -->|HTTP local| S["server.py<br/>API + segurança"]
    D["desktop/<br/>janela Electron"] -.->|abre| UI
    S --> ST["store.py<br/>JSON atômico + .bak"]
    S --> E["engine.py"]
    E --> R["motor/ (Rust)<br/>vários núcleos"]
    S --> X["eps.py<br/>EPS conferido"]
    S --> W["tools/dwgconv<br/>DWG (C#)"]
    UI -.->|opcional| ED["editor/<br/>solver WASM"]
    S -.->|NEST_LOCAL=1| L["local/&lt;nome&gt;/<br/>módulos locais"]
```

<details>
<summary><b>Estrutura de pastas</b></summary>

<br>

| Caminho | Papel |
|---|---|
| `index.html` | Interface (HTML e CSS) |
| `app.js` | Lógica da página, leitura de DXF/SVG |
| `geomopt.js` | Otimizador de geometria (roda em `geomopt.worker.js`) |
| `server.py` | Servidor local e rotas da API |
| `engine.py` | Prepara o encaixe (canto, sentido, corte comum), chama o motor e acompanha a tarefa |
| `geom.py` | Geometria das peças: girar, espelhar, distância real entre contornos |
| `motor/` | O algoritmo de encaixe, em Rust |
| `eps.py` | Geração do EPS e conferência por releitura |
| `store.py` | Gravação dos dados em JSON |
| `editor/`, `esboco/` | Editor de Peças e o solver paramétrico (Rust → WASM) |
| `tools/dwgconv/` | Conversor DWG próprio |
| `desktop/`, `installer/` | Janela Electron e gerador do instalador |
| `docs/` | Contratos, decisões e identidade visual (`docs/marca/identidade.html`) |
| `bench.py` | Mede chapas usadas e aproveitamento de um projeto gravado |
| `tests/` | Testes automáticos |

</details>

<details>
<summary><b>Módulos locais</b></summary>

<br>

Uma pasta `local/<nome>/` com `api.py` vira um módulo próprio, que fica fora do instalador e só liga com `NEST_LOCAL=1`. O servidor entrega só os arquivos listados em `STATIC` e repassa `/api/local/<nome>/…` para `handle()`.

Quatro módulos vão no repositório e entram nos testes: **Produção** (chão de fábrica, com o número da peça desenhado dentro do contorno), **Demandas**, **Custos** e **Indicadores**. Os demais ficam só na máquina de quem os usa — o `.gitignore` ignora `local/*` e abre exceção para esses quatro. Quem clonar o projeto recebe os quatro e precisa pedir os outros a quem os tem.

</details>

<details>
<summary><b>Dados e backup</b></summary>

<br>

Tudo fica na pasta `data/`, que **não vai para o repositório**:

- `store.json`: índice de produtos e planejamentos, presets, configurações e a área de encaixe.
- `product_<id>.json`: peças e arquivos de origem de cada produto.
- `plan_<id>.json`: encaixe salvo do planejamento (peças, chapas, posições e definição usada).
- `project_<id>.json`: área de encaixe (e projetos antigos, guardados).
- `part_<id>.json`: peças-modelo da biblioteca do editor.
- `rede.json`, `sessoes.json`: acesso pela rede e sessões do PIN (só o hash do token).
- `history.jsonl`, `exports.jsonl`: histórico e exportações.

A gravação é atômica e mantém uma cópia `.bak`. Um arquivo corrompido é preservado ao lado, nunca apagado, e o `.bak` válido volta a ser o principal. Se os dois estiverem ruins, a página mostra erro em vez de abrir vazia.

**Backup automático:** ao ligar, o servidor copia `data/` para `data/backups/AAAA-MM-DD/` (uma vez por dia, guarda os 14 mais recentes). Para restaurar, feche o servidor, copie os arquivos do dia desejado de volta para `data/` e ligue de novo.

</details>

<details>
<summary><b>Vários aparelhos ao mesmo tempo</b></summary>

<br>

- `store.json` grava item por item: dois aparelhos mexendo em produtos, planos ou presets diferentes não se atrapalham. Se os dois mudam o mesmo item, fica o que chegou primeiro e o outro recebe aviso.
- Projeto ou produto aberto em dois aparelhos: o primeiro edita e o outro fica só leitura, com a faixa "Em edição no …" e o botão **Assumir edição**. Quando o dono sai, o outro assume sozinho. A trava fica na memória do servidor e vence em 20 s sem sinal.
- Cada aba visível avisa o servidor a cada 5 s (`/api/presence`) e recebe as mudanças dos outros sem recarregar. Com o servidor fora, aparece "reconectando…" e a aba volta sozinha.
- Encaixe: rodam 2 ao mesmo tempo; os seguintes (até 6) esperam na fila, que aparece como "Na fila (Nº)".

</details>

<details>
<summary><b>Editor de Peças (detalhes técnicos)</b></summary>

<br>

Com `editor/editor.js` presente, `/api/modules` responde `"editor": true` e cada peça ganha o botão **Editar peça**. Sem o arquivo, nada aparece. O servidor entrega só os cinco arquivos da pasta; a CSP permite WebAssembly (`'wasm-unsafe-eval'`), nunca `eval`. O instalador não leva `editor/` nem `esboco/`.

Para gerar o solver, em `esboco/`:

```bash
cargo build --release --target wasm32-unknown-unknown
wasm-bindgen --target web --out-dir ../editor <o .wasm gerado>
```

- O esboço fica na peça do produto (`sketch`) e os parâmetros no produto (`params`); o formato está em [`docs/EDITOR-CONTRATO.md`](docs/EDITOR-CONTRATO.md). O servidor confere tudo antes de gravar (tipos, números finitos, IDs únicos, referências, limites, 2 MB por esboço).
- Peças importadas de DXF/DWG guardam as entidades de origem (linhas, arcos, círculos, polilinhas com bulge) para o editor.
- Variantes viram produtos novos (`origin` aponta a base e a revisão dela).
- O encaixe leva só o contorno. Se a geometria mudar depois do envio, aparece "Peças alteradas desde o encaixe — reencaixar" e a exportação fica bloqueada até reenviar. Arquivos de corte nunca levam cotas nem esboço.

</details>

### 🧬 Otimizador de geometria

Desenhos de CAD costumam chegar com o contorno partido em muito mais pontos do que a forma precisa. O otimizador (`geomopt.js`) junta esses segmentos enquanto você revisa a importação, deixando a peça com menos nós e o encaixe mais rápido.

Ele trabalha **sem perda**: cada redução é conferida contra o contorno original (caixa, área, perímetro, sentido, fechamento, distância de Hausdorff e cruzamentos). Qualquer conferência que falhe devolve o contorno como veio do arquivo e grava o motivo, que aparece na revisão. O desvio aceito é de 0,000001 mm.

- Roda num **Web Worker**, sem travar a página, com prazo por peça e no total.
- Sem Worker, com falha ou fora do prazo, a peça segue com a geometria original e a revisão avisa.
- Só a importação do **Encaixar** passa por ele. O módulo local de orçamento tem leitura própria e não usa.
- Para desligar: no console do navegador, `localStorage.setItem('nest-geomopt','off')`.

No teste de desempenho, 200 peças saíram de 82.800 para 18.800 nós em cerca de 1 segundo.

---

## 🔒 Segurança

- O servidor atende só em `127.0.0.1` e serve apenas a página e a API.
- Recusa `Host` diferente do esperado (contra DNS rebinding) e gravações vindas de outros sites (cabeçalho `Origin`).
- Só um servidor por porta: um segundo `iniciar.bat` avisa e fecha.

**Acesso pela rede** (Sistema › Acesso pela rede, desligado por padrão): outros computadores e celulares do mesmo Wi-Fi entram por `http://<IP do computador>:8080` com o PIN de 6 dígitos mostrado no computador principal.

- Sessão de 30 dias por cookie `HttpOnly` / `SameSite=Strict`.
- 5 PINs errados bloqueiam aquele IP por 5 minutos; gerar PIN novo derruba todas as sessões.
- O PIN e a chave liga/desliga só aparecem no próprio computador (`/api/rede` recusa pedidos da rede).

> [!WARNING]
> O acesso pela rede é HTTP sem criptografia. Use só em rede de confiança. Na primeira vez, o Windows pergunta se libera o programa no firewall.

---

## 🧪 Testes

```bash
py -3 qa.py all
```

Lint, checks de JavaScript e todos os testes (núcleo e módulos) com cobertura, em paralelo, uma vez só. A mutação do que mudou desde o último commit é `py -3 qa.py mutate`, e a dos módulos JavaScript é `py -3 qa.py mutate-js`; a regra completa está em [docs/QUALIDADE.md](docs/QUALIDADE.md).

**Testes do núcleo**: gravação de dados, EPS, DWG, segurança do servidor, acesso pela rede, concorrência, módulos locais, limites e fila do encaixe, Editor de Peças e o encaixe de ponta a ponta (estes pulam se o motor não estiver compilado). O GitHub Actions compila o motor Rust antes de rodar a suíte, a cada push e pull request.

<details>
<summary><b>Testes de fluxo completo (Node.js)</b></summary>

<br>

Precisam do Node.js com o pacote `jsdom` instalado em qualquer pasta (`npm i jsdom` e `NODE_PATH` apontando para o `node_modules` dela):

```bash
node tests/e2e_jsdom.js
node tests/editor_e2e.js
```

`tests/editor_e2e.js` testa a integração do Editor de Peças com um `editor/` falso numa pasta temporária (não precisa do módulo compilado).

</details>

### 📊 Medir o aproveitamento

```bash
python bench.py --seconds 30
```

Lê os projetos gravados em `data/` (sem alterar nada), roda o encaixe e mostra, por material e espessura, as chapas usadas, o comprimento usado na última chapa e o aproveitamento. Serve para comparar o motor antes e depois de uma mudança, com peças reais.

Para medir o custo da importação e do otimizador de geometria:

```bash
py -3 qa.py bench-geomopt
```

---

## ⚠️ Limitações conhecidas

- **O EPS ainda não foi testado em máquina de corte**, nem no CorelDRAW ou Ghostscript.
- **Eixo Y do EPS:** a origem segue a tela (canto superior esquerdo). Confirme o que a sua máquina espera antes de cortar.
- **Curvas viram retas:** arcos e círculos são convertidos em polilinhas; o EPS sai só com segmentos de reta.
- **Blocos de DXF (INSERT) não são lidos:** o programa avisa e pede confirmação; no CAD, exploda os blocos. POLYLINE antiga, SPLINE e ELLIPSE são lidas e convertidas em polilinha.
- **Modelos e cores são compartilhados** entre todos os projetos.
- Peças idênticas no mesmo arquivo viram quantidade; entre arquivos diferentes nunca se fundem.

---

<div align="center">
<sub>CutFlow · Encaixe Chapa · feito para a produção de estofados</sub>
</div>
