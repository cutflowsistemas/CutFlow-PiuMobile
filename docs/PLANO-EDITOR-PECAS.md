# Plano — Editor de Peças Paramétrico 2D (localizado no código)

Fonte: `plano_editor_pecas_parametrico_2d_solidcraft_cadcraft.md` (decisões de 16/10/2026).
Este arquivo não repete a especificação: liga cada item ao ponto real do código em 18/10/2026
(branch `relatorio-simples-cotas`, commit `9af1e1d`) e corrige o que o plano supôs diferente.

## 1. Correções ao plano (o que o código mostra)

| Plano supôs | Realidade | Efeito no plano |
|---|---|---|
| "82 testes existentes" | 98 funções `def test` em 14 arquivos `tests/test_*.py`, mais `tests/e2e_jsdom.js`, `tests/sim_check.js`, `tests/qr_check.js` | Regressão = `python -m unittest` + os 3 `.js` |
| Peça tem `rev` própria; encaixe guarda rev por peça | Revisão existe só por **arquivo**: `store.save_project` (`store.py:259`) incrementa `rev` do `product_<id>.json` e devolve 409 (`store.Conflict`) se a rev enviada diverge | Não criar `rev` por peça: usar a `rev` do produto (ver §4) |
| Encaixe referencia peças do produto por ID | `sendPlan()` (`app.js:2085`) **copia** as peças dos produtos para o projeto (novos IDs, campo `product: r.id`). Editar o produto depois não altera o projeto | "Desatualizado" = produto mudou depois do envio, não peça mudou dentro do encaixe |
| Precisa marcar encaixe desatualizado | Já existe para mudanças dentro do projeto: `nestSig()` (`app.js:418`) + `savedNestStale()` (`app.js:433`) bloqueia "Abrir encaixe" (`app.js:892`) | Reaproveitar; só falta o caso produto-editado-após-envio |
| `sig` identifica geometria | `sig` = área/4, maior lado, menor lado, nº de furos (`app.js:95`). Edição de nós que preserve área e caixa não muda `sig` | Não usar `sig` como detector de mudança de geometria |
| Módulos opcionais "no padrão de `cam.py`/`sim.js`" | Padrão real: `server.py:61-67` (`labels_available`, `cnc_available`), `/api/modules` (`server.py:374`), lista branca de scripts em `_static` (`server.py:350`), carga dinâmica em `loadModules()` (`app.js:2160`) | Editor segue igual (§3) |
| Limite de 2 MB para `sketch` | Hoje só há `MAX_BODY` = 100 MB por POST (`server.py:37`) e nenhuma validação de `parts[]` além de "é lista" (`store.py:265`) | Validação de `sketch`/`params` é código novo em `store.py` |
| Verificar Rust/WASM antes da Fase 2 | Instalado: rustc/cargo 1.99.1, alvo `wasm32-unknown-unknown`, `wasm-bindgen` 0.2.129 | Pré-requisito da Fase 2 já atendido nesta máquina |
| Crate Rust novo | `motor/` é crate sem dependências ("compila offline") | `esboco/` como crate separado, não dentro de `motor/` (solver terá dependências; motor fica intocado) |

## 2. Onde cada parte do sistema já está

| Assunto | Local |
|---|---|
| Importação DXF → pontos | `splinePts` `app.js:11`, `arcPts` `app.js:24`, `bulgePts` `app.js:26`, `parseDXF` `app.js:31` |
| Camadas `REBAIXO_x` / `POCKET_x` / `FURO_x` | `PK_LAYER` `app.js:81`; viram `pk[]` em `makeParts` |
| Contornos, furos, área | `makeParts(rings,name)` `app.js:82` → `{rings,w,h,A,holes,pk?}` (normaliza para origem 0,0) |
| Assinatura e inclusão na lista | `addParts` `app.js:94` — **grava em `S.parts` (projeto)**, não no produto |
| Normalização ao ler peça | `normPart` `app.js:142` |
| Estado do produto aberto | `PR` `app.js:1888`; gravação com rev `app.js:1899`; `pagehide` `app.js:1902` |
| Abrir produto / cards | `openProduct` `app.js:1903`, `renderProduct` `app.js:1924`, card da peça `app.js:1932-1941` |
| Edição de campos do card | delegação `#prodParts` `change` `app.js:1991`; excluir `app.js:1989`; modo edição `PR.edit` |
| Rota de gravação | `POST /api/product/<id>` → `store.save_project(..., "product")` (`server.py:522-528`) |
| Backup | `atomic_write` grava `.bak` (`store.py:125`); `snapshot` diário (`store.py:278`) |
| Envio ao encaixe | `sendPlan` `app.js:2085` |
| Atalhos de teclado existentes | `app.js:1175` (encaixe manual; já ignora INPUT/SELECT/TEXTAREA), `app.js:1467` (Esc) |
| Escape de texto | `esc()` usado em todos os templates de card |
| Instalador | `installer/build.ps1:20-26` copia lista fixa de arquivos — `editor/` e `esboco/` ficam fora sem mudança alguma |

## 3. Arquivos — previstos × reais

| Arquivo | Ação | Detalhe |
|---|---|---|
| `editor/editor.js`, `editor/sketch.js` | novo | Módulo opcional |
| `editor/esboco.wasm`, `editor/esboco.js` | gerado | `wasm-bindgen --target web` a partir de `esboco/` |
| `esboco/` (Cargo.toml, src/, tests/, THIRD-PARTY.md) | novo | Crate separado de `motor/` |
| `server.py` | alterar | `editor_available()` ao lado de `server.py:66` (`(ROOT/"editor"/"editor.js").is_file()`); chave `"editor"` em `/api/modules` (`server.py:375`); `_static` (`server.py:350`) passa a servir `/editor/editor.js`, `/editor/sketch.js`, `/editor/esboco.js`, `/editor/esboco.wasm` (lista branca, `Content-Type: application/wasm`) só quando disponível |
| `store.py` | alterar | `validate_sketch()` / `validate_params()` chamadas em `save_project` quando `kind == "product"` (limites do plano §10) |
| `app.js` | alterar | `loadModules` (`app.js:2160`): carregar `/editor/editor.js` se `m.editor`; botão "Editar peça" no card (`app.js:1932`) só com o módulo; `sendPlan` grava `prodRev`; aviso de desatualização (§4) |
| `index.html` | alterar | Contêiner do editor em tela cheia, oculto por padrão |
| `tests/test_sketch.py` | novo | Validação servidor (estilo de `tests/test_store.py`) |
| `tests/sketch_check.js` | novo | Estilo de `tests/sim_check.js` |
| `docs/EDITOR_SOLVER_DECISION.md` | novo | Matriz CADCraft × SolidCraft (ainda não feita) |
| `README.md` | alterar | Como compilar e ativar |
| `installer/build.ps1` | nenhuma | Já exclui por lista branca; só conferir após cada fase |

## 4. Desatualização do encaixe (substitui §9 do plano)

1. Produto já tem `rev` (arquivo). `sendPlan` passa a guardar na peça copiada `prodRev: d.rev`.
2. Ao abrir o projeto/encaixe, comparar `prodRev` de cada peça com a `rev` atual do produto (`/api/product/<id>` ou índice). Se maior: avisar "Peças alteradas desde o encaixe — reencaixar" e manter exportação bloqueada como já faz `savedNestStale()`.
3. Atenção: `rev` do produto sobe também ao mudar nome/quantidade. Para não dar falso positivo, guardar além disso um hash dos `rings`+`pk` da peça (`geo`) calculado ao salvar no editor e comparar esse.
4. Conflito entre janelas: já resolvido por `store.Conflict` → 409; o editor só precisa enviar `rev: PR.rev` como `app.js:1899`.

## 5. Fluxo de salvar no código real

Esboço → recursos → tessellation (erro de corda ≤ 0,05 mm) → `makeParts(rings)` (`app.js:82`) →
`sig` com a mesma fórmula de `addParts` (`app.js:95`; extrair em `partSig(p)` para não duplicar,
pois `addParts` empurra em `S.parts` e não serve para o produto) → substituir campos derivados
da peça em `PR.doc.parts` mantendo `id`, `qty`, `rot`, `mirror`, `gap`, `mar`, `mat`, `th`, `name` →
`POST /api/product/<id>` com `rev`.

Cuidado: `makeParts` translada para a origem (0,0) e pode devolver **várias** peças se o desenho
tiver contornos externos separados. O editor deve recusar salvar quando o resultado ≠ 1 peça.

## 6. Ordem de trabalho

1. **Fase 0 (pendente):** inspecionar CADCraft e SolidCraft (código, licença, dependências, WASM) e gravar `docs/EDITOR_SOLVER_DECISION.md`. Nada da Fase 2 antes disso.
2. **Fase 1:** forma livre — só JS (`editor/editor.js`), sem WASM. Itens tocados: `server.py` (módulo), `app.js` (botão, `loadModules`, `partSig`), `index.html`, `tests/sketch_check.js`. Aceite do plano + regressão completa.
3. **Fase 2:** `esboco/` + adaptador do solver escolhido; `sketch` na peça; `validate_sketch` em `store.py`.
4. **Fase 3:** `params` no produto; avaliador de expressões no Rust (sem `eval`); `src` em `parseDXF` (`app.js:31`).
5. **Fase 4:** recursos de marcenaria (rebaixo/furo cego saem como `pk[]`, mesmo formato de `makeParts`); variantes = produtos novos criados pela mesma chamada de `app.js:1968`.
6. **Fase 5:** acabamento. Arquivos de corte (`eps.py`, exportação DXF/DWG) nunca recebem cotas.

## 7. Regressão de referência

```bash
python -m unittest discover -s tests
node tests/e2e_jsdom.js
node tests/sim_check.js
node tests/qr_check.js
```
