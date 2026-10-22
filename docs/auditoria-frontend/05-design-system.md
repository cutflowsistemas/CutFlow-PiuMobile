# 05 · Design system

Base: os tokens que já existem no `:root` de `index.html` e a identidade CutFlow (`docs/marca/identidade.html`). Nada de biblioteca nova: tudo em CSS custom properties no mesmo bloco `<style>`.

## Tokens

### Cores (existentes, mantidas)

| Token | Valor | Uso |
|---|---|---|
| `--bg` | `#0b0f14` | fundo da página |
| `--bg2` | `#101720` | menu lateral |
| `--sf` / `--sf2` / `--sf3` | `#151d27` / `#1b2633` / `#243244` | superfícies em 3 níveis (card, card em foco, hover) |
| `--ln` / `--ln2` | `#283444` / `#3a4a60` | bordas normal e forte |
| `--fld` | `#0d131b` | fundo de campo |
| `--tx` / `--mu` | `#f1f5f9` / `#9aa9ba` | texto principal e secundário |
| `--ac` | `#38bdf8` | primária, foco, item atual |
| `--alt` | `#6366f1` | seleção secundária |
| `--on` | `#04121c` | texto sobre `--ac` |
| `--ok` / `--warn` / `--bad` | `#34d399` / `#fbbf24` / `#fb7185` | sucesso, alerta, erro |

**Novos (em uso):** `--focus: 2px solid var(--ac)` (contorno de foco de botões, `summary`, checkbox e stepper) · `--dis: .4` (opacidade de desabilitado). `--info` não foi criado: informação usa `--ac`.

### Tipografia (nova escala, troca os 14 tamanhos atuais)

| Token | Tamanho | Uso |
|---|---|---|
| `--t-xs` | 11px | rótulos de grupo do menu, badges |
| `--t-sm` | 12px | ajuda, metadados, rótulos de campo |
| `--t-md` | 13px | texto base de painel e cards |
| `--t-base` | 14px | corpo |
| `--t-lg` | 16px | título de card, campos no celular |
| `--t-xl` | 20px | título de seção do painel |
| `--t-2xl` | 24px | título da tela |

Pesos: 400 texto, 500 rótulo/botão, 600 subtítulo, 700 título. Altura de linha 1,45 (atual). Números em `tabular-nums` (já global).

### Espaço, forma e altura

- Espaçamento: `--s1..--s5` = 4, 8, 12, 16, 24 (existentes) + `--s6: 32px` (em uso). `--s7` não foi criado: nenhum espaço de 48 px no app.
- Raios: **novo** `--r1: 4px` (amostras, pontos, barras de progresso), `--r2: 6px` (campos, botões), `--r: 8px` (cards), **novo** `--r3: 12px` (modais, painéis grandes), **novo** `--pill: 999px` (chips, badges). Nenhum raio em px solto no `index.html` desde o lote 2.
- Altura de controle: sem token. No desktop a altura vem do padding do botão; no celular, `min-height: 40px` (regra de 760 px, ampliada no lote 9 para linha de checkbox, `summary` e `textarea`).

### Movimento

| Token | Valor | Uso |
|---|---|---|
| `--motion-fast` | 120ms | hover, press, foco |
| `--motion-base` | 200ms | dropdowns, toasts, abas, troca de tela |
| `--motion-slow` | 280ms | modais, painel lateral |
| `--ease` | `cubic-bezier(.2,.8,.2,1)` | existente, entradas |

## Botões

| Variante | Classe | Quando | Hoje |
|---|---|---|---|
| Primária | `.pri` | 1 por tela: a ação que conclui a tarefa | existe (22 usos) |
| Secundária | (padrão) | demais ações | existe |
| Discreta | `.ghost` (criada) | voltar ("‹ Produtos", "‹ Planejamentos"), "Limpar busca" | em uso |
| Destrutiva | `.danger` | excluir; sempre com confirmação `#ask` | existe (2 usos) |
| Ícone | `.icon` | ação sem texto, sempre com `aria-label` | existe |

Estados: hover (`--sf3`), press (`transform: scale(.98)`), foco (`--focus`), desabilitado (`opacity: var(--dis)`, `cursor: not-allowed`, motivo por perto), carregando (texto terminado em "…" e **novo** `aria-busy="true"`, que hoje não é usado em nenhum lugar).

## Situação → controle (como fica aplicado ao CutFlow)

| Situação | Controle | Aplicação aqui |
|---|---|---|
| Liga/desliga com efeito imediato | Switch | modo Edição do produto (PRO-001), Modo escuro do editor |
| Sim/não que só vale ao salvar | Checkbox | "Espelhar" por peça, opções de EPS |
| 2 a 4 opções exclusivas | Controle segmentado | "Chapa por chapa / Todas em um arquivo" já é assim |
| 5 a ~15 opções | Select | Giro, Rotação, Pós-processador |
| Muitas opções / da API | Select com busca | presets (ainda poucos: manter select) |
| Filtros rápidos | Chips | filtros do Planejamento (já são chips) |
| Alternar visões | Abas | abas de material no Encaixar (já são abas) |

Nenhuma troca de controle está proposta além do PRO-001, que mantém o mesmo `<input type="checkbox">`.

## Componentes padronizados

Botão, campo (`label.f` + controle), select, checkbox (`label.f.chk`), switch (`.switch`, CSS sobre checkbox com `role="switch"`), chip, badge de status (o `.st` existente, agora com borda; sem classe `.badge` duplicada), card (`.pcard`), seção recolhível (`details`), modal (`.modal > .box`), toast (`#toast`), estado vazio (`.board-empty`). Sem skeletons: os carregamentos do app são curtos e já têm barra de progresso no encaixe.

Ícones de módulo: os símbolos do sprite (`i-box`, `i-plan`, `i-nest`, `i-export`, `i-cnc`, `i-presets`, da identidade CutFlow) ficam como estão, no menu, no título de cada tela e no cabeçalho do painel. Nenhum lote remove ou troca esses ícones.

## Estratégia de migração

1. Declarar os tokens novos no `:root` (sem mudar nada visível).
2. Trocar valores soltos por tokens, regra a regra (GLB-005), conferindo capturas.
3. Criar `.ghost`, `.badge` e o switch, e migrar: cards de Produtos e Planejamento → painel do produto → Exportar → CNC → Presets.
4. Editor de Peças por último (EDT-003), porque tem CSS próprio isolado em `#pe`.

## Animações e microinterações

| Onde | O quê | Duração |
|---|---|---|
| Botões | fundo e borda no hover; `scale(.98)` no clique | fast |
| Troca de tela | `fade` existente | base |
| Cards de lista | entrada em cascata existente (`--i × 40ms`), limitada aos 12 primeiros | base |
| Modais | fundo `opacity`, caixa `translateY(8px)` → 0 | slow |
| Toast | entrada de baixo com `opacity` + `translateY` | base |
| `details` recolhível | rotação da seta | fast |
| Item recém-salvo | contorno `--ac` que some em 700 ms (`.flash`, só `opacity`), no preset salvo ou atualizado | — |

Regras: só `transform` e `opacity`; nada em loop; nunca atrasar uma confirmação; tudo desligado em `prefers-reduced-motion` (regra global que já existe em `index.html:402`).

Editor de Peças: as 101 cores fixas do `editor.css` viraram tokens `--pe-c-<hex>` (e `--pe-r-<hex>` para `rgba`); `#pe.pe-dark` redefine todos, sem filtro CSS.
