# 01 · Inventário completo

Estado inicial: branch `auditoria-frontend` criada a partir de `cotas-acompanham` em `eadf034` (20/10/2026). Alteração preexistente do usuário não commitada: `motor/src/main.rs` (não tocada). Pastas `brag-output*` não rastreadas (não tocadas).

Tipo de evidência: **[E]** inspeção estática (código) · **[V]** inspeção visual (navegador) · **[T]** teste executado.

## Stack [E]

| Item | O que existe |
|---|---|
| Framework | Nenhum. HTML + JavaScript puro (`index.html` 752 linhas com todo o CSS; `app.js` 2.329 linhas) |
| Servidor | `server.py` (biblioteca padrão do Python), serve estáticos e `/api/*` |
| CSS | Um bloco `<style>` em `index.html`, com tokens em `:root` (cores, raios `--r`/`--r2`, espaçamento `--s1..--s5`, `--ease`). Tema escuro único (`color-scheme:dark`) |
| Ícones | Sprite SVG inline (`<symbol id="i-*">` em `index.html`), traço `currentColor`, classe `.ic` |
| Fontes | `--sans`: Inter → Segoe UI Variable → system-ui (sem carregar webfont) |
| Tabelas, gráficos, formulários | Sem biblioteca. Desenho das chapas em SVG gerado por `app.js` |
| Animação | CSS puro: `@keyframes in` e `fade`, `--ease: cubic-bezier(.2,.8,.2,1)`, `prefers-reduced-motion` respeitado (`index.html:402`) |
| Módulos opcionais | Editor de Peças (`editor/editor.js` + `editor.css`, WASM `esboco`), Etiquetas (`etiquetas.js`), Simulação CNC (`sim.js`), listados por `GET /api/modules` |
| Estado | Objeto global `S` em `app.js`; persistência em `POST /api/store` (autosave) e `localStorage` (1 uso: migração de presets antigos, `app.js:1719`) |
| Segurança | CSP própria (`server.py:40`), PIN para acesso pela rede (`/api/login`) |

## Rotas da API [E] (`server.py`)

GET: `/api/modules`, `/api/rede`, `/api/store`, `/api/history`, `/api/nest/poll/<id>`.
POST: `/api/login`, `/api/rede`, `/api/dwg`, `/api/nest`, `/api/nest/start`, `/api/nest/stop/<id>`, `/api/store`, `/api/history`, `/api/eps`, `/api/gcode`, `/api/dxf-dwg`.

Não há roteamento por URL no front: a tela é trocada por `showView(v)` (`app.js:1732`) e `main[data-view]`. Nada vai para a URL (nem hash).

## Módulos e telas

Menu lateral (`index.html:429-442`), agrupado em Início / Produção / Configurações. No celular (≤760 px) vira barra inferior.

| Módulo | `data-view` | Tela principal (centro) | Painel direito | Estados encontrados |
|---|---|---|---|---|
| Produtos | `produtos` | `#prodboard`: lista de cards de produto, busca, "Projetos antigos" | Resumo do produto (vazio até abrir) | lista, busca sem resultado, produto aberto (cards de peças), modo edição liga/desliga (`#prodEdit`), confirmação de exclusão |
| Planejamento | `planejamento` | `#planboard`: lista com filtros Todos / Planejado / Encaixado | Edição do planejamento | lista, planejamento aberto |
| Encaixar | `encaixe` | `#stage` com chapas (zoom, ajustar, painel) | Chapa por material, espaço/margem, rotação, tempo, opções, botão Encaixar | sem resultado, calculando (progresso), resultado com abas por material |
| Exportar | `export` | `#stage` (mesmo do Encaixar) | Trabalho, arquivos de corte EPS/DXF/DWG/SVG, sobra, relatório PDF, etiquetas | bloqueado (sem encaixe), liberado |
| Usinagem CNC | `cnc` | `#cboard`: seletores de material/chapa, recalcular, simular, gerar G-code, legenda | Máquina e pós-processador, ferramentas, estratégias | vazio ("Nada para usinar ainda"), com caminhos, simulação (`#simModal`) |
| Presets | `presets` | `#stage` (mesmo do Encaixar) | Leitura de arquivos, novo preset, lista de presets, acesso pela rede | único |
| Importar | `import` (oculto no menu) | — | Arquivos soltos + revisão | aberto por `showView('import')` em botões `[data-go-import]` (`app.js:731`); a revisão abre `#impModal` |
| Modelos | `pecas` (oculto no menu) | `#board`: peças do projeto | Modelos | sem entrada pelo menu; tratado em `showView` (`app.js:1734`) e no botão Encaixar (`app.js:1755`) |
| Editor de Peças | overlay `#partEditor` | Editor estilo CAD, tema claro (com "Modo escuro" desde `eadf034`) | PropertyManager à esquerda, estado do esboço à direita | aberto por "Editar peça" no card da peça (exige modo edição do produto) |

Modais: `#modal` (Prévia do relatório), `#ask` (confirmação genérica), `#impModal` (Revisar importação), `#simModal` (Simulação 2D/3D). Toast: `#toast` com `role="status"`.

## Layout compartilhado [E][V]

- `nav.rail`: marca CutFlow, três grupos, botão "Recolher menu". Três estados: expandido, recolhido (só ícones, `data-tip`), barra inferior no celular.
- Topo `header`: status de gravação ("salvo 07:39"), chip de estado ("pronto para encaixar") e o botão primário **Encaixar** em todas as telas.
- `main` em três colunas no desktop: menu, centro (`.board` ou `#stage`), painel `aside` de 380 px (`--panel`) com botão de mostrar/esconder.
- Breakpoints: 1359 px, 1100 px, 760 px.

## Componentes e variantes [E]

- Botões no HTML: 67; no `app.js`: 53 gerados. Variantes: padrão (sem classe), `.pri` (22 usos), `.danger` (2), `.icon` (5 + gerados), `.nav`, `.tab`, `.mat-chip`, `.pcard-open`, `.pcard-del`, `.psum-del`, `.tile-del`, `.preset-item`, `.tool-item`, `.tray-it`, `.mrow`, `.medit`.
- Não existe variante "discreta" (ghost) declarada: "Abrir →" nos cards e "Excluir produto" no painel são estilos locais.
- Controles no HTML: 28 `select`, 29 `number`, 16 `checkbox`, 4 `search`, 3 `file`, 2 `color`, 1 `range`, 0 `radio`. Todos têm rótulo (por `<label>` que envolve o controle) ou `aria-label`; os dois selects do topo da CNC têm só `aria-label`.
- Cards: `.pcard` (produto e planejamento), card de peça, `.xcard` (exportar), item de preset, item de ferramenta.

## Integrações e dados

- Todas as telas dependem de `GET /api/store`. Escritas: autosave (`POST /api/store`), histórico, importação (`/api/dwg`), encaixe (`/api/nest*`), exportações.
- Acesso pela rede exige PIN; local não tem login.
- Ambiente de teste identificado: configuração `nesting-teste` em `.claude/launch.json` com `NEST_DATA` em pasta temporária. Hoje ela está vazia, então não há dados descartáveis para testar escrita.

## Testes existentes [E][T]

| Comando | Resultado na linha de base (20/10/2026) |
|---|---|
| `py -m unittest discover -s tests -p "test_*.py"` | **[T]** 133 testes, OK (68 s) |
| `node tests/sketch_check.js` | **[T]** OK |
| `node tests/qr_check.js` | **[T]** OK |
| `node tests/sim_check.js` | **[T]** OK |
| `node tests/e2e_jsdom.js`, `editor_e2e.js`, `editor_ui_check.js` | **Não executados**: falta o pacote `jsdom` nesta máquina |
