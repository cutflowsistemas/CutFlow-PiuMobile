<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/marca/svg/piu-core-horizontal.svg">
  <img alt="Piu Core" src="docs/marca/svg/piu-core-horizontal-claro.svg" width="380">
</picture>

### Encaixe de peças em chapa (nesting) para a estrutura de estofados

Importe os desenhos, organize por produto e planejamento, deixe o motor distribuir tudo nas chapas<br>
e exporte os arquivos prontos para a máquina de corte.

[![Testes](https://github.com/cutflowsistemas/CutFlow/actions/workflows/test.yml/badge.svg)](https://github.com/cutflowsistemas/CutFlow/actions/workflows/test.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Rust](https://img.shields.io/badge/motor-Rust-000000?logo=rust&logoColor=white)
![JavaScript](https://img.shields.io/badge/interface-HTML%20%2B%20JS%20puro-F7DF1E?logo=javascript&logoColor=black)
![Windows](https://img.shields.io/badge/instalador-Windows-0078D6?logo=windows&logoColor=white)
![Entrada](https://img.shields.io/badge/importa-DXF%20%C2%B7%20DWG%20%C2%B7%20CDR%20%C2%B7%20SVG-38bdf8)
![Saída](https://img.shields.io/badge/exporta-EPS%20%C2%B7%20DXF%20%C2%B7%20DWG%20%C2%B7%20SVG%20%C2%B7%20PDF-6366f1)

[Recursos](#-recursos) ·
[Módulos](#-módulos) ·
[Telas](#️-telas) ·
[Como rodar](#-como-rodar) ·
[Como usar](#-como-usar) ·
[Arquitetura](#️-arquitetura) ·
[Segurança](#-segurança) ·
[Testes](#-testes) ·
[Limitações](#️-limitações-conhecidas)

<br>

<img src="docs/img/encaixe.png" alt="Tela de encaixe do Piu Core: chapa de 1850 por 2750 mm com 17 peças encaixadas e 81,8% de aproveitamento" width="900">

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
Rotação livre ou em passos, espelhamento, preenchimento de furos. Roda no servidor em vários núcleos (motor Rust), de 6 s a 2 h, com prévia ao vivo e botão para parar e ficar com o melhor até ali. Com o servidor fora, um motor de reserva no navegador assume. No ajuste manual, a roda gira a peça e o botão do meio arrasta a vista.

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
Presets: chapas, materiais e espessuras padrão. Sistema: acesso por outros aparelhos da rede local com usuário e senha (vários ao mesmo tempo sem conflito), backup, módulos, licença e **tema de cor** (Padrão, Lima, Âmbar, Rubi, Violeta, Esmeralda e Claro), que vale em todos os módulos.

</td>
</tr>
</table>

**E também:** importação com revisão (peças, material, espessura e avisos de cada arquivo; camadas `REBAIXO_x` e `FURO_x` viram rebaixo e furo cego) · [otimizador de geometria](#-otimizador-de-geometria) que enxuga os nós do desenho sem mudar a peça · detecção de duplicados por SHA-256 · **chapas desenhadas**, não retangulares e com furos, desenhadas no editor ou importadas de um contorno · **corte da sobra** reto, em L ou acompanhando o contorno das peças, com a sobra mínima que você definir · **corte comum** para fresa (pelo diâmetro) ou laser e faca · relatório PDF que economiza tinta (fundo branco, peças só com contorno e espessura de linha à escolha) · encaixe salvo no planejamento com toda a configuração usada · histórico de importações, alterações e exportações · **licença por máquina** e **módulos `.cfmod` assinados**, conferidos a cada carga · layout responsivo para desktop, tablet e celular.

---

## 🧩 Módulos

Além do núcleo (Produtos, Planejamento, Encaixar, Exportar), o Piu Core tem sete módulos de fábrica, que entram neste repositório e nos testes, mas só aparecem na tela com `NEST_LOCAL=1` (os cinco primeiros também no programa instalado, com uma licença válida que os libere; o Monitoramento e o Inventário não vão em instalador). O núcleo funciona inteiro sem nenhum deles.

Para criar um módulo novo, siga o padrão em [docs/MODULOS.md](docs/MODULOS.md).

<table>
<tr>
<td width="50%" valign="top">

**Produção**<br>
Transforma o planejamento em ordem de produção e acompanha o chão de fábrica. Abas: Chão de fábrica, Ordens de produção, Cronoanálise, Cadastros.

- A OP nasce do planejamento; o operador aponta início, pausa (com motivo) e conclusão por chapa, com cronômetro.
- Cada chapa mostra a miniatura do encaixe e o botão **Ver encaixe**, com o número de cada peça dentro do contorno real.
- A fila ordena por prazo e marca atrasadas, vencendo hoje e em andamento.
- Cronoanálise grava o tempo padrão por produto × etapa, usado depois em Custos.
- Abre no tablet do chão com um usuário marcado como aparelho do chão de fábrica, e dentro dela o login por nome e código de 4 dígitos.

</td>
<td width="50%" valign="top">

**Demandas**<br>
Pedidos entre setores: abrir, aceitar, pausar, comentar e concluir, com o escritório acompanhando o atraso. Abas do escritório: Painel, Solicitações, Histórico, Calendário, Cronoanálise, Administração (Setores, Usuários, Expediente). No tablet: Recebidas e Enviadas.

- Solicitação com setor, responsável, prioridade (Baixa a Urgente) e prazo.
- Aceitar, pausar com motivo, retomar, comentar, anexar foto ou PDF e concluir.
- Painel do escritório com fila por criticidade: atrasada, urgente, pausada há tempo, sem aceite.
- Calendário de prazos (mês, semana, dia), Gantt na Cronoanálise e tempo contado só no horário de serviço (Expediente, por setor, com feriados).
- Avisos por pessoa: som, vibração, horário de silêncio e "urgente fura".
- Entra com o mesmo usuário de aparelho do chão que a Produção, numa aba separada.
- Usa fonte e tema próprios, sincronizados com o tema do Piu Core.

</td>
</tr>
<tr>
<td valign="top">

**Custos**<br>
Quanto custou (ou vai custar) um pedido: material consumido mais horas de trabalho. Abas: Custo do pedido, Preços e taxas, Como é calculado.

- Separa o custo em material e em mão de obra e máquina, por produto, por etapa e por chapa.
- Usa o tempo real apontado no tablet quando a Produção existe; senão, o estimado da cronoanálise.
- "Sobra que volta ao estoque", em %, sai do custo do pedido.
- Preço de chapa por material × espessura e custo-hora por etapa, cadastrados à parte.
- Exporta CSV. Só grava `data/custos.json` — lê o resto sem alterar.

</td>
<td valign="top">

**Indicadores**<br>
Painel gerencial, só de leitura, sobre planejamentos, encaixes, exportações e, se a Produção existir, o chão de fábrica. Tela única, sem abas.

- Período (hoje, 7 dias, 30 dias ou personalizado) com filtro por material e por cliente.
- Funil planejado → encaixado → em corte → cortado → entregue, aproveitamento médio e refugo em m².
- Com a Produção ligada: quem está fazendo o quê ao vivo, eficiência por operador e por etapa, paradas por motivo.
- Atualiza sozinho a cada 5 s. **Não grava nada.**
- Exporta CSV e imprime.

</td>
</tr>
<tr>
<td colspan="2" valign="top">

**Fiscal**<br>
Importa notas fiscais (NF-e, NFC-e, CT-e e NFS-e nacional) e audita cada uma. Telas: Início, Importar, Clientes, Notas, Auditoria, NFS-e, Simulador, Créditos, Diagnóstico IA, Ajuda e Gestão.

- Envia XML, ZIP ou o arquivo SPED Fiscal; a auditoria das regras (incluindo IBS/CBS da Reforma Tributária e ISS) roda sozinha, e o SPED é cruzado com as notas importadas.
- Diagnóstico por nota com o trecho do XML, como corrigir, a base legal, o texto para o fornecedor e o PDF para imprimir.
- Créditos de IBS/CBS por fornecedor ou mês, painel de conformidade, exportação em CSV e Excel.
- Usa o login do Piu Core: o computador principal e o administrador veem tudo; os demais precisam do módulo no cadastro e de um perfil dado em Fiscal › Gestão. Aparelho do chão não abre.
- Dados em `data/fiscal.db` (SQLite). A única consulta pela internet é a de CNPJ (BrasilAPI), quando pedida no cadastro do cliente.
- É um porte do aplicativo Nay Fiscal: servidor em Python e a tela original em React, já compilada na pasta do módulo (fonte em [tools/fiscal-web](tools/fiscal-web/README.md)).

</td>
</tr>
<tr>
<td colspan="2" valign="top">

**Monitoramento**<br>
A saúde desta máquina e do Piu Core ao vivo, a cada segundo. Só o computador principal e administradores. Tela única.

- Nota de saúde, processador, memória, disco e rede, núcleos, encaixes em andamento, tempo de resposta por rota, telas abertas e acessos pela rede.
- Histórico de 15 minutos a 7 dias, disponibilidade de 30 dias, alertas com limites editáveis, gargalos, capacidade, processos, saúde dos discos, integridade dos dados e exportação em CSV.
- O que não tem fonte confiável aparece como indisponível, com o motivo; nenhum número é estimado sem base.
- Grava só o próprio histórico (`data/monitoramento/`, no máximo 20 MB, fora do backup) e as regras de aviso. Os avisos aparecem apenas com a tela aberta.
- Medido para Windows; no Linux faltam disco, energia e alguns detalhes. Custo medido com `py -3 local/monitoramento/bench_monitoramento.py`. Guia completo, com imagens, de como ler cada bloco e achar erros e gargalos: [docs/guia-monitoramento.pdf](docs/guia-monitoramento.pdf). Detalhes técnicos em [CONTRATO.md](local/monitoramento/CONTRATO.md).

</td>
</tr>
<tr>
<td colspan="2" valign="top">

**Inventário**<br>
Cadastro dos aparelhos e máquinas da fábrica, novos ou usados: o que é, onde está e quanto custou. Abas: Itens e Locais.

- Código próprio (`PM-0001`, editável), nome, categoria, marca, modelo, nº de série, descrição, fotos, setor, posição e responsável.
- Dados da compra (data, valor pago na época, fornecedor, nota fiscal anexada, garantia), situação e histórico de mudanças e manutenções.
- Busca e filtros por local, categoria, situação e faixa de valor; totais da lista e exportação para planilha.
- Etiqueta com QR code do código para colar na máquina.
- Quem tem o módulo cadastra e move; dar baixa, reativar e excluir ficam com o computador principal ou um administrador.
- Grava `data/inventario.json` e os anexos em `data/inventario-anexos/` (até 150 MB), os dois dentro do backup.

</td>
</tr>
</table>

<table>
<tr>
<td width="34%"><img src="docs/img/producao.png" alt="Tela de Produção, chão de fábrica"><p align="center"><sub><b>Produção</b>: fila do chão de fábrica por operador</sub></p></td>
<td width="33%"><img src="docs/img/custos.png" alt="Tela de Custos"><p align="center"><sub><b>Custos</b>: material, mão de obra e custo por produto</sub></p></td>
<td width="33%"><img src="docs/img/indicadores.png" alt="Tela de Indicadores"><p align="center"><sub><b>Indicadores</b>: cartões do período e aproveitamento por material</sub></p></td>
</tr>
</table>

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
<td><img src="docs/img/exportar.png" alt="Exportação"><p align="center"><sub><b>Exportar</b>: formato, corte, relatório e as chapas a exportar</sub></p></td>
<td><img src="docs/img/editor.png" alt="Editor de Peças"><p align="center"><sub><b>Editor de Peças</b>: esboço paramétrico 2D</sub></p></td>
</tr>
<tr>
<td><img src="docs/img/presets.png" alt="Presets de encaixe"><p align="center"><sub><b>Presets</b>: chapa e parâmetros por material e espessura</sub></p></td>
<td><img src="docs/img/sistema.png" alt="Tela de Sistema"><p align="center"><sub><b>Sistema</b>: tema, acesso pela rede, backup, módulos e licença</sub></p></td>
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

Requisitos: **Python 3.10 ou mais novo** e o pacote **`cryptography`**, que o backup criptografado e a licença usam. A página é HTML e JavaScript puros, sem `npm install`.

```bash
pip install cryptography
python server.py
```

Abra http://127.0.0.1:8080. No Windows, basta dar dois cliques em `iniciar.bat`, que liga o servidor e abre o navegador.

### Motor de encaixe

O encaixe de verdade é feito pelo motor em Rust, no servidor. Compile com o [Rust](https://rustup.rs) instalado:

```bash
cd motor
cargo build --release
```

O servidor encontra o executável sozinho em `motor/target/release/` e avisa no início se não achou. Um executável mais velho que `motor/src/main.rs` é ignorado: recompile depois de mexer no motor. Sem o executável, o pedido de encaixe falha dizendo como resolver — o servidor **não** tem um motor de reserva em Python.

<details>
<summary><b>O motor do navegador (reserva)</b></summary>

<br>

A página tem um segundo motor, em JavaScript, para o programa não ficar parado quando o servidor some. A caixa **"Motor do servidor (Rust, melhor aproveitamento)"**, na tela de Encaixar, vem marcada: enquanto estiver assim, o encaixe roda no servidor. O navegador assume em dois casos: quando você desmarca a caixa e quando o servidor está desligado (aí aparece "Servidor indisponível…; usando o motor do navegador").

O motor do navegador aproveita menos e tem limites próprios:

- Ignora canto de início, sentido do avanço e peças paralelas, que só existem no servidor.
- Usa resolução de grade de no mínimo 3 mm, mesmo que você peça menos.
- **Não encaixa chapa desenhada** (não retangular): nesse caso o programa pede para ligar o servidor.

Erro do servidor (arquivo recusado, fila cheia, falha na tarefa) não cai para o navegador: a mensagem aparece e o encaixe para, para você não receber um resultado pior sem perceber.

</details>

<details>
<summary><b>DWG: conversor próprio e ODA de reserva</b></summary>

<br>

DWG é lido e gravado pelo conversor próprio `tools/dwgconv` (C#, ACadSharp, licença MIT). Ele lê DWG do R14 ao 2018+ e grava DWG 2004. Para compilar (.NET SDK 10):

```bash
cd tools/dwgconv
dotnet build -c Release
```

O [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter) é opcional e entra de formas diferentes nos dois sentidos:

- **Ler DWG:** o conversor próprio vai primeiro; o ODA só é chamado quando ele não dá conta (DWG anterior ao R14).
- **Gravar DWG:** o ODA vai primeiro, porque grava qualquer versão sem o AutoCAD pedir recuperação; sem ele, o conversor próprio grava em DWG 2004.

DXF e SVG não dependem de nenhum dos dois.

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
| `NEST_MODULES` | Pasta dos módulos locais quando o programa está instalado (a janela Electron aponta para lá) |
| `NEST_LICENSE` | Caminho do arquivo de licença (padrão: `data/licenca.cflic`) |

Existem ainda `NEST_LOCAL_DIR`, `NEST_SEM_COREL` e `NEST_PUBKEY_TEST`, usadas só pelos testes para não escrever na pasta real, pular o que depende do CorelDRAW e trocar a chave pública.

</details>

<details>
<summary><b>Gerar o instalador</b></summary>

<br>

`installer\build.ps1` gera `installer\out\EncaixeChapa-Setup-<versão>.exe` com a janela do programa (Electron), o motor Rust e o conversor DWG em arquivo único (sem .NET no cliente). O servidor vai **compilado com Nuitka**: o cliente não recebe nenhum `.py` e não precisa de Python instalado — o build trava se sobrar código-fonte na pasta. O JavaScript e o CSS saem minificados, e a janela liga o servidor escondido e o desliga ao fechar (`desktop/main.js`).

```powershell
powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Version 2.0.0
```

Na máquina que gera o instalador: Inno Setup 6 (`winget install JRSoftware.InnoSetup`), Rust, Node.js (o `npx` baixa o Electron e o esbuild), .NET SDK 10, Python 3.14 de python.org e o compilador C do Visual Studio Build Tools, que o Nuitka usa. `-CertThumbprint` assina o executável.

> [!NOTE]
> Enquanto `installer\EULA.txt` estiver marcado como rascunho ou tiver campo em aberto, o nome do arquivo gerado termina em `-teste`.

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
    S --> B["backup.py<br/>.cfbak criptografado"]
    UI -.->|servidor fora| N["motor do navegador<br/>reserva, aproveita menos"]
    UI -.->|na importação| G["geomopt.worker.js<br/>otimiza a geometria"]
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
| `backup.py` | Backup `.cfbak` criptografado e restauração |
| `licenca.py`, `assinatura.py` | Licença da máquina e conferência das assinaturas Ed25519 |
| `modpack.py` | Empacota e confere os módulos `.cfmod` |
| `local/` | Módulos locais (Produção, Demandas, Custos, Indicadores, Fiscal, Monitoramento, Inventário e os seus) |
| `qa.py` | Autoteste: lint, testes, cobertura e mutação |
| `editor/`, `esboco/` | Editor de Peças e o solver paramétrico (Rust → WASM) |
| `tools/dwgconv/` | Conversor DWG próprio |
| `desktop/`, `installer/` | Janela Electron e gerador do instalador |
| `docs/` | Contratos, decisões e a [identidade visual](docs/marca/identidade.html) |
| `bench.py` | Mede chapas usadas e aproveitamento de um projeto gravado |
| `tests/` | Testes automáticos |

</details>

<details>
<summary><b>Módulos locais</b></summary>

<br>

Uma pasta `local/<nome>/` com `api.py` vira um módulo próprio, que fica fora do instalador e só liga com `NEST_LOCAL=1`. O servidor entrega só os arquivos listados em `STATIC` e repassa `/api/local/<nome>/…` para `handle()`. O que cada um faz está em [Módulos](#-módulos); aqui só o funcionamento técnico.

Seis módulos vão no repositório e entram nos testes: **Produção**, **Demandas**, **Custos**, **Indicadores**, **Fiscal** e **Monitoramento**. Os demais ficam só na máquina de quem os usa — o `.gitignore` ignora `local/*` e abre exceção para esses seis. Quem clonar o projeto recebe os seis e precisa pedir os outros a quem os tem.

A tela do Fiscal é a única que precisa de compilação, e só quando o fonte em `tools/fiscal-web` muda (o resultado já vai no repositório, em `local/fiscal`; não edite lá os arquivos `.js`, `.css` e `.woff2`):

```bash
cd tools/fiscal-web
npm install
npm test
npm run build
```

Arquivo novo gerado na pasta do módulo só passa a ser servido depois de reiniciar o servidor.

Cada módulo cria o próprio botão no menu, por isso a ordem depende da pasta: Demandas entra na seção Produção, logo depois de Exportar; Custos, Indicadores e Produção entram no topo de Configurações, antes de Presets, e Fiscal antes deles. Monitoramento também entra em Configurações, antes de Presets, só para o computador principal e administradores. O perfil de operador do PIN do chão de fábrica só enxerga Produção e Demandas, e dentro deles só as rotas de apontar e abrir solicitação — nada de cadastro nem administração.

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
- `rede.json`, `sessoes.json`, `usuarios.json`: acesso pela rede, sessões (só o hash do token) e usuários (senha só em hash scrypt).
- `history.jsonl`, `exports.jsonl`: histórico e exportações.
- `licenca.cflic`: a licença do programa.
- `backup.json`: a configuração do backup (destino, intervalo e a senha protegida pelo DPAPI).
- `<módulo>.json`: os dados de cada módulo local ligado (por exemplo `producao.json`, `custos.json` e `demandas.json`).
- `demandas-anexos/`: os arquivos anexados às demandas.
- `fiscal.db`: o banco do módulo Fiscal (clientes, notas com o XML, achados e envios). Entra no `.cfbak` com limite próprio de 1 GB (os demais dados seguem com 512 MB). Se ele estiver danificado ou passar do limite, o backup dos demais dados é feito mesmo assim, com o nome terminado em `-sem-fiscal.cfbak` e um aviso na tela Sistema; restaurar esse arquivo não mexe no Fiscal atual, e o último backup completo não é apagado pela limpeza dos antigos. Com o banco apenas ocupado, o backup falha e é tentado de novo. A cópia diária interna não o inclui.
- `backups/`, `logs/`: as cópias diárias e o registro do servidor (3 arquivos de até 1 MB).

A gravação é atômica e mantém uma cópia `.bak`. Um arquivo corrompido é preservado ao lado, nunca apagado, e o `.bak` válido volta a ser o principal. Se os dois estiverem ruins, a página mostra erro em vez de abrir vazia.

**Cópia diária interna:** ao ligar, o servidor copia `data/` para `data/backups/AAAA-MM-DD/` (uma vez por dia, guardando as 14 mais recentes). É a rede de segurança contra engano, não contra perder o computador.

**Backup em arquivo `.cfbak`** (Sistema › Backup): gera um arquivo único **criptografado com senha** (AES-GCM, chave derivada por scrypt) na pasta que você escolher — pen drive, rede, o que for. Leva os dados, os anexos das Demandas e os módulos locais ligados.

- **Automático:** marque a opção e diga de quantas em quantas horas e quantos arquivos manter. O servidor confere sozinho a cada 5 minutos. Para rodar sem perguntar nada, a senha fica em `data/backup.json` protegida pelo **DPAPI do Windows**, que só a devolve na mesma conta de usuário e na mesma máquina. Ela nunca é enviada para a página, e `backup.json` não entra no próprio backup.
- **Restaurar pela própria tela:** escolha o arquivo e informe a senha. Antes de trocar qualquer coisa, os dados atuais vão para `data/backups/antes-restaurar-<hora>/`, e as sessões de login caem.

> [!IMPORTANT]
> Guarde a senha do backup em outro lugar. O arquivo `.cfbak` é aberto só com ela, e não há como recuperá-la a partir do arquivo. A cópia protegida em `data/backup.json` serve ao backup automático desta máquina e não ajuda se você precisar restaurar em outro computador.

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

- O esboço fica na peça do produto (`sketch`) e os parâmetros no produto (`params`); o formato está em [`docs/EDITOR-CONTRATO.md`](docs/EDITOR-CONTRATO.md). O caminho até aqui está em [`docs/PLANO-EDITOR-PECAS.md`](docs/PLANO-EDITOR-PECAS.md) e a escolha do solver em [`docs/EDITOR_SOLVER_DECISION.md`](docs/EDITOR_SOLVER_DECISION.md). O servidor confere tudo antes de gravar (tipos, números finitos, IDs únicos, referências, limites, 2 MB por esboço).
- Peças importadas de DXF/DWG guardam as entidades de origem (linhas, arcos, círculos, polilinhas com bulge) para o editor.
- Variantes viram produtos novos (`origin` aponta a base e a revisão dela).
- O encaixe leva só o contorno. Se a geometria mudar depois do envio, aparece "Peças alteradas desde o encaixe — reencaixar" e a exportação fica bloqueada até reenviar. Arquivos de corte nunca levam cotas nem esboço.

</details>

### 🧬 Otimizador de geometria

Desenhos de CAD costumam chegar com o contorno partido em muito mais pontos do que a forma precisa. O otimizador (`geomopt.js`) junta esses segmentos enquanto você revisa a importação, deixando a peça com menos nós e o encaixe mais rápido.

Ele trabalha **sem perda**: cada redução é conferida contra o contorno original (caixa, área, perímetro, sentido, fechamento, distância de Hausdorff e cruzamentos). O desvio aceito é de **0,005 mm**, e na prática o medido fica perto de zero. Qualquer conferência que falhe devolve o contorno como veio do arquivo e grava o motivo, que aparece na revisão.

- Roda num **Web Worker**, sem travar a página, com prazo de 250 ms por peça e 1,5 s no total.
- Sem Worker, com falha ou fora do prazo, a peça segue com a geometria original e a revisão avisa.
- Só a importação do **Encaixar** passa por ele. O módulo local de orçamento tem leitura própria e não usa.
- Para desligar: no console do navegador, `localStorage.setItem('nest-geomopt','off')`.

Medido com `py -3 qa.py bench-geomopt`, num arquivo de 150 peças e 64.260 nós: sem limite de tempo, cai para 52.260 nós (−18,7%) em 2,7 s. Com o prazo padrão, faz metade das peças em 1,5 s e deixa a outra metade como veio. Em arquivos bem pesados o prazo acaba antes de otimizar qualquer peça — nesse caso nada muda e nada se perde.

---

## 🔒 Segurança

- Com o acesso pela rede desligado (o padrão), o servidor atende só em `127.0.0.1` e serve apenas a página e a API. Ligando o acesso, ele passa a atender a rede local.
- Recusa `Host` diferente do esperado (contra DNS rebinding) e gravações vindas de outros sites (cabeçalho `Origin`).
- Cabeçalhos de defesa em toda resposta: `Content-Security-Policy` (sem `eval`, sem `object`, sem `iframe`) e `Referrer-Policy: same-origin`. Quem ainda não se identificou só pode mandar corpo de até 64 KB.
- Só um servidor por porta: o segundo avisa em vez de subir.

**Acesso pela rede** (Sistema › Acesso pela rede, desligado por padrão): outros computadores e celulares do mesmo Wi-Fi entram por `http://<IP do computador>:8080` com **usuário e senha**, cadastrados no módulo fixo **Usuários**. O mesmo vale para o domínio hospedado (abaixo).

**Módulo Usuários** (menu Configurações, só no computador principal): cria usuário e senha e marca a quais módulos cada um tem acesso. Exemplo: o usuário `gustavo` com só Demandas vê só Demandas; qualquer outra rota responde 403 no servidor.

- O computador principal entra direto, sem login. O login vale só para quem vem pela rede, pelo túnel ou pelo domínio.
- Senha guardada com scrypt e sal próprio em `data/usuarios.json`, nunca em texto. Mínimo de 8 caracteres.
- Os módulos liberados são lidos do cadastro a cada pedido: editar, desativar ou excluir um usuário vale na hora. Trocar a senha, desativar ou excluir derruba as sessões dele.
- Núcleo (Produtos, Planejamento, Encaixar, Exportar, Presets): o servidor libera as rotas do núcleo a quem tenha **qualquer** uma dessas telas; a granularidade por tela do núcleo é do menu. Cada módulo de fábrica (Produção, Demandas, Custos, Indicadores) é recusado individualmente no servidor; o Monitoramento só atende o computador principal e administradores, mesmo com o módulo marcado no cadastro.
- **Pessoa nas Demandas** (campo do usuário, aparece com Demandas marcado): liga o login a uma pessoa já cadastrada nas Demandas. Ao entrar, o usuário cai direto nas Demandas **como essa pessoa**, sem a tela "Quem é você?" e sem o código de 4 dígitos, e não troca de pessoa nem vê o modo Escritório. A pessoa vem do cadastro (servidor), nunca do pedido: um `tk` de outra pessoa enviado pelo navegador é ignorado. Cada pessoa só pode estar ligada a um usuário; ligar libera as Demandas sozinho; se a pessoa for desativada nas Demandas, a tela avisa para falar com o administrador. Sem ligação, tudo segue como antes (Escritório ou "Quem é você?" no aparelho do chão).
- **Aparelho do chão de fábrica** (opção no usuário): troca o programa pela tela de tablet, só com Produção e Demandas, sem o resto. É o antigo PIN do chão.
- Usuários, Sistema (rede, backup, módulos e licença) nunca abrem pela rede: só no computador principal.
- Sessão de 30 dias por cookie `HttpOnly` / `SameSite=Strict` (e `Secure` quando a conexão vem por túnel). Botão Sair no menu.
- 5 logins errados bloqueiam aquele IP por 5 minutos (conta o IP real do túnel).
- Sem licença válida, o servidor recusa as rotas do programa.
- Quem tinha sessão aberta pelo PIN precisa entrar de novo: o PIN deixou de existir.

**Túnel da Cloudflare:** um pedido que chega por `cloudflared` sai de `127.0.0.1`, mas vem da internet. O servidor reconhece isso pelo cabeçalho `Cf-Connecting-Ip`, trata o pedido como remoto e exige o login. Aceita `*.trycloudflare.com` (com o acesso pela rede ligado) e o domínio próprio listado na variável `NEST_HOSTS` (vírgula separa vários).

**Domínio próprio (`NEST_HOSTS`):** o `iniciar.bat` lê o domínio de `local\hospedado.txt` (uma linha, fora do Git), define `NEST_HOSTS` e avisa se o serviço `cloudflared` não estiver rodando. Com isso o servidor continua ouvindo só em `127.0.0.1` (a rede local segue fechada), mas aceita o `Host` do domínio, o `Origin` `https://<domínio>` e o IP real em `Cf-Connecting-Ip`, só quando o pedido vem do `cloudflared` (loopback). Pelo domínio ninguém é administrador: o login é sempre exigido, e usuários, rede, backup, módulos e licença respondem 403. A rota do túnel na Cloudflare aponta para `http://127.0.0.1:8080`. O túnel publica o programa, não protege os dados: o backup fora da máquina continua necessário.

> [!WARNING]
> O acesso pela rede é HTTP sem criptografia. Use só em rede de confiança. Na primeira vez, o Windows pergunta se libera o programa no firewall.

---

## 🧪 Testes

```bash
py -3 qa.py all
```

Lint, checks de JavaScript, os testes de unidade do motor Rust (`cargo test`) e todos os testes de Python (núcleo e módulos) com cobertura, em paralelo, uma vez só. A mutação do que mudou desde o último commit é `py -3 qa.py mutate`, e a dos módulos JavaScript é `py -3 qa.py mutate-js`; a regra completa está em [docs/QUALIDADE.md](docs/QUALIDADE.md).

**Testes do núcleo** (29 arquivos em `tests/`): gravação de dados, EPS, DWG, CDR, segurança do servidor, acesso pela rede, usuários e login, aparelho do chão de fábrica, concorrência, backup, licença, módulos `.cfmod`, módulos locais, instalador, limites e fila do encaixe, o gancho que mede os pedidos, Editor de Peças e o encaixe de ponta a ponta (estes pulam se o motor não estiver compilado).

**No GitHub Actions** (a cada push e pull request): compila o motor Rust, roda `cargo test`, depois `tests/` e os testes dos módulos `producao`, `custos`, `indicadores`, `fiscal` e `monitoramento`. Os testes que precisam de `jsdom` rodam só na máquina.

<details>
<summary><b>Comandos do <code>qa.py</code></b></summary>

<br>

| Comando | O que faz |
|---|---|
| `all` | Lint, JavaScript, testes e cobertura — o de sempre |
| `unit` | Só os testes de unidade (núcleo e módulos) |
| `js` | Sintaxe dos arquivos JavaScript e os checks que usam `jsdom` |
| `lint` | Lint do Python (`ruff`) |
| `cover` | Cobertura; `--estrito` falha se o escopo crítico ficar abaixo da meta |
| `mutate` | Mutação do Python que mudou desde o último commit |
| `mutate-js` | Mutação dos módulos JavaScript (hoje, `geomopt.js`) |
| `bench-geomopt` | Mede o custo da importação e do otimizador de geometria |

</details>

<details>
<summary><b>Testes de fluxo completo (Node.js)</b></summary>

<br>

São onze, e o `py -3 qa.py js` roda todos. Precisam do `jsdom` (em um `node_modules/` do projeto ou apontado por `NODE_PATH`; instale com `npm i jsdom`, ou use o de `tools/fiscal-web/node_modules`); sem ele, os checks de tela são pulados com aviso.

| Arquivo | Cobre |
|---|---|
| `tests/e2e_jsdom.js` | A página inteira: importar, encaixar, exportar, presets, temas, prévia do PDF |
| `tests/geomopt_check.js` | O otimizador de geometria |
| `tests/sketch_check.js` | O esboço do Editor de Peças |
| `tests/editor_e2e.js` | Integração do Editor com um `editor/` falso (não precisa do módulo compilado) |
| `tests/editor_ui_check.js` | A interface do Editor |
| `tests/backup_ui_check.js` | A tela de backup |
| `tests/producao_check.js` | O módulo Produção |
| `tests/demandas_check.js` | O módulo Demandas |
| `tests/modulos_locais_check.js` | O carregamento dos módulos locais |
| `tests/fiscal_check.js` | O módulo Fiscal: cadastrar cliente, importar XML, ver a nota, auditar, exportar |
| `tests/monitoramento_check.js` | A tela do Monitoramento: leituras ao vivo, períodos, alertas, regras e exportação |

Os testes de Python do Fiscal ficam em `local/fiscal/test_fiscal_*.py` e os da tela React em `tools/fiscal-web/test` (`npm test`, fora do `qa.py`).

```bash
node tests/e2e_jsdom.js
```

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
- **Corte da sobra pelo contorno das peças:** os degraus acompanham a caixa de cada peça, não o contorno real, então peça curva deixa uma folga a mais. Em chapa desenhada, a linha de corte atravessa a caixa da chapa em vez de parar no contorno.
- **O motor do navegador aproveita menos** que o do servidor e ignora canto de início, sentido e peças paralelas.
- **Modelos e cores são compartilhados** entre todos os projetos.
- Peças idênticas no mesmo arquivo viram quantidade; entre arquivos diferentes nunca se fundem.

---

<div align="center">

<img src="docs/marca/svg/piu-core.svg" width="36" alt="">

<sub>Piu Core · Encaixe Chapa · feito para a produção de estofados</sub>

</div>
