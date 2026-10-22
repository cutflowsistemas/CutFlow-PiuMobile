# 06 · Registro de implementação

Plano aprovado pelo usuário em 20/10/2026 ("pode iniciar o plano").

| Lote | Itens | Arquivos | Testes | Commit | Data |
|---|---|---|---|---|---|
| 1 · P1 de clareza e teclado | PRO-001, CNC-001, GLB-004, GLB-009, GLB-001 | `index.html`, `app.js` | 133 Python OK; sketch/qr/sim OK; verificação Playwright `lote1` | ver `git log` ("Lote 1") | 20/10/2026 |
| 2 · Tokens | GLB-005, GLB-006 | `index.html`, `app.js` | 133 Python OK; sketch/qr/sim OK; capturas `depois/` nas 3 larguras | ver `git log` ("Lote 2") | 20/10/2026 |
| 3 · Layout global e navegação | GLB-002, GLB-003, GLB-007, GLB-008 | `index.html`, `app.js` | 133 Python OK; sketch/qr/sim OK; capturas `depois/` nas 3 larguras | ver `git log` ("Lote 3") | 20/10/2026 |
| 4 · Formulários e seletores | PRO-003, ENC-001, ENC-002, ENC-003, EXP-001, EXP-002 | `index.html`, `app.js` | 133 Python OK; sketch/qr/sim OK; verificação Playwright `lote4` e capturas `depois/` | ver `git log` ("Lote 4") | 20/10/2026 |
| 5 · Listas | PRO-002, PRO-004, PLA-001, PLA-002 | `index.html`, `app.js` | 133 Python OK; sketch/qr/sim OK; verificação Playwright `lote5` e capturas `depois/` | ver `git log` ("Lote 5") | 20/10/2026 |
| 6 · CNC e Presets | CNC-002, PRE-001 | `index.html`, `app.js` | 133 Python OK; sketch/qr/sim OK; capturas `depois/` | ver `git log` ("Lote 6") | 20/10/2026 |
| 7 · Editor de Peças | EDT-001, EDT-002 (EDT-003 bloqueado) | `editor/editor.js`, `editor/editor.css` | 133 Python OK; sketch/qr/sim OK; verificação Playwright `lote7` | ver `git log` ("Lote 7") | 20/10/2026 |
| 8 · Microinterações | tokens de movimento | `index.html` | 133 Python OK; sketch/qr/sim OK; reduced-motion conferido | ver `git log` ("Lote 8") | 20/10/2026 |
| 9 · Celular e acessibilidade | alvos de toque no celular | `index.html` | 133 Python OK; sketch/qr/sim OK; verificação Playwright `a11y` | ver `git log` ("Lote 9") | 20/10/2026 |
| 10 · Pendências | design system restante, IMP-001, ENC-004, EXP-003, EDT-003, `jsdom`, servidor de teste | `index.html`, `app.js`, `editor/editor.js`, `editor/editor.css` | 133 Python; sketch/qr/sim; `e2e_jsdom`, `editor_e2e`, `editor_ui_check` | ver `git log` ("Pendências") | 20/10/2026 |

## Lote 1 · o que mudou

- **PRO-001:** `#prodEdit` continua o mesmo `<input type="checkbox">` com o mesmo `onchange`; ganhou `role="switch"`, classe `.switch` no rótulo e texto "Edição". Faixa `#prodLock` ("Somente leitura…") aparece quando a edição está desligada (`renderProduct`, `app.js`). Campos `disabled` agora têm borda tracejada, fundo transparente e texto apagado (regra global de `input:disabled`/`select:disabled`).
- **CNC-001:** `#cGroup` e `#cSheet` dentro de `<label class="f">` com "Material e espessura" e "Chapa" (o `aria-label` saiu: o rótulo visível dá o nome). Sem encaixe, mostram "Encaixe primeiro" e "—".
- **GLB-009:** sem encaixe, `#cMsg` diz "Encaixe as peças para gerar os caminhos da fresa." (antes ficava vazio). Exportar já tinha o motivo; Produto ganhou a faixa do PRO-001.
- **GLB-004:** um `keydown` de Tab mantém o foco dentro do modal aberto (`#ask` por cima dos outros; senão o último `.modal` visível). Sem `inert`, então não há o que desfazer ao fechar.
- **GLB-001:** `#go` perdeu `pri` no HTML; `showView` põe `pri` só em Encaixar e Exportar. Mesmo botão, mesma ação, mesmo lugar.

Nota de implementação: a classe do switch é `.switch` porque `.sw` já existe (amostra de cor).

## Lote 2 · o que mudou

- **GLB-005:** tokens `--t-xs` (11) a `--t-2xl` (24), `--r1` (4), `--r3` (12) e `--pill` no `:root`. Os 104 `font-size` em px do `<style>` viraram tokens (11,5 e 12,5 → 12; 13,5 → 13; 14,5 → 14; 15 e 17 → 16; 18 e 19 → 20; 22 → 24) e os 31 raios soltos viraram `--r1`, `--r3` ou `--pill`. Só o CSS do `index.html`; tamanhos de texto em SVG do `app.js` não mudaram.
- **GLB-006:** 23 mensagens do `app.js` e 4 textos do `index.html` usam “ ” em vez de aspas retas.

## Lote 3 · o que mudou

- **GLB-002:** o estado vazio do `#stage` tem três frases (`.ev-encaixe`, `.ev-export`, `.ev-presets`) e o CSS mostra a da tela atual por `main[data-view]`. O vazio "Importe um arquivo para começar." (sem peças) não mudou.
- **GLB-003:** nas listas, o painel mostra totais: Produtos, Peças e Unidades (somas do índice de produtos); Planejamentos e a contagem por status que existe. A frase "Abra um…" continua embaixo.
- **GLB-007:** no celular, Planejamento e Usinagem CNC mostram "Planejar" e "CNC" (`data-short` no `span`, via `::after`); o botão ganhou `aria-label` com o nome completo.
- **GLB-008:** no celular, só em Produtos e Planejamento, `main` vira coluna flexível e o painel vai para depois do conteúdo; o cabeçalho repetido do produto (`#prodSide .psum-hd`) some no celular. Encaixar, Exportar, CNC e Presets ficam como antes.
- Ajuste do lote 1: o texto da faixa de somente leitura ficou num `span`, para não quebrar em colunas no celular.

## Lote 4 · o que mudou

- **PRO-003:** grade de peças do produto (`.ptiles`) com mínimo de 290 px por card; com o menu recolhido em 1440, nenhum select de giro corta o valor.
- **ENC-001:** espaço e margem vindos do preset (`readonly`) aparecem como valor, sem caixa; o botão "Editar" continua liberando a edição como antes.
- **ENC-002:** cada bloco de material ganhou um botão de recolher (`[data-gmin]`, `aria-expanded`); recolhido, mostra "Chapa L × A mm · espaço N mm · margem N mm". O estado fica em memória (`GMIN`), não é salvo. Com os 2 blocos recolhidos em 1280×800, "Rotação" sobe de y=873 para y=329.
- **ENC-003 (novo):** "Início do encaixe" e "Sentido" em linhas próprias.
- **EXP-001:** botão primário desabilitado usa o mesmo visual dos outros desabilitados (o EPS "Chapa por chapa" não parece mais selecionado sem encaixe); checkboxes lado a lado alinhados pelo topo.
- **EXP-002:** a linha da sobra divide 3:2, e "Corte em L (degrau)" cabe inteiro.
- Correção feita antes do commit: uma inserção de CSS tinha separado o seletor `.grp .row3`; restaurado e conferido no diff.

## Lote 5 · o que mudou

- **PRO-002:** cards de Produtos e Planejamento mais baixos (padding 12/14, gap 8; card de produto passou a 146 px em 1440); "Abrir →" em azul e peso 500; lixeira com 36 px, sempre visível (opacidade .8) e 12 px de distância. O card inteiro continua abrindo, como antes.
- **PRO-004:** a mensagem de busca sem resultado (Produtos e Planejamento) tem "Limpar busca"; ele zera o campo, dispara o mesmo `input` de sempre e devolve o foco ao campo.
- **PLA-001:** badges de status com borda na cor do status; "Planejado" ficou mais claro.
- **PLA-002:** marcas repetidas numa lista ganham "·2", "·3" na ordem de criação (o PLANEJAMENTO-3 original fica "P3"; a cópia, "P3·2").

## Lote 6 · o que mudou

- **CNC-002:** `.cnc-legend` fica oculta enquanto não há chapas para usinar (`renderCnc`); com caminhos, volta no mesmo lugar. Não foi movida para a barra do quadro: sem encaixe de teste não dá para conferir a posição nova.
- **PRE-001:** em Presets, a ordem passou a ser Leitura de arquivos → **Presets salvos** (lista, com a dica "clique em um para carregar no formulário") → **Preset** (formulário, explicação, botões Salvar/Aplicar/Atualizar/Excluir). Mesmos `id`s e os mesmos handlers; Acesso pela rede ficou onde estava.

## Lote 7 · o que mudou

- **EDT-001:** `.pe-hint` (faixa de atalhos) pode encolher (`flex:1 1 auto; min-width:0`) e termina em reticências quando falta espaço; o texto inteiro fica no `title`. Em 1440 cabe inteiro, até "Ctrl+S".
- **EDT-002:** o toast do editor foi para dentro de `.pe-gfx` e fica no canto inferior direito do desenho (12 px das bordas, até 420 px de largura), sem cobrir a peça no centro. Mesmo `data-r="toast"`, mesma função `toast()`.
- **EDT-003 (bloqueado):** trocar o filtro do modo escuro por cores próprias mexe em ~100 cores fixas do `editor.css`, incluindo as de estado do esboço (azul subdefinido, preto definido, vermelho conflito). Sem o `editor_ui_check` (precisa de `jsdom`) não há regressão automática; fica para depois de aprovar o `jsdom`.

## Lote 8 · o que mudou

- O app já tinha as microinterações do design system: entrada de modal (`fade` + `pop`), toast, listas em cascata ao entrar na tela, setas de `details`, troca de tela e `prefers-reduced-motion` desligando tudo. Nada novo foi adicionado.
- Tokens `--motion-fast` (.12 s), `--motion-base` (.2 s) e `--motion-slow` (.28 s) no `:root`; 58 durações soltas de `transition`/`animation` viraram tokens (.1–.15 → fast; .16–.22 → base; .25–.36 → slow). Ficaram de fora o pulso de "calculando" (1,2 s, só enquanto calcula) e a barra de progresso (.5 s linear, acompanha o progresso real).

## Lote 9 · o que mudou

- Verificação por script (sem axe, que não está no projeto) nas 6 telas, em 390 e 1440 px: todo controle visível tem nome acessível, nenhuma tela rola na horizontal, e 15 Tabs em Produtos passam só por elementos com foco visível.
- Achado e corrigido no celular: linhas de checkbox (20 px), `summary` (39 px) e `textarea` abaixo de 40 px. Regra nova só no bloco de 760 px: `.f.chk, summary, textarea` com `min-height: 40px`. No desktop nada muda (`min-height` 0).

## Lote 10 · pendências fechadas

- **Design system:** `--s6`, `--focus` e `--dis` criados e em uso; `.ghost` criada (voltar, "Limpar busca"); destaque `.flash` no preset salvo ou atualizado. `--s7`, `--h`, `--info` e `--ease-out` não foram criados por não terem uso; o `05` foi corrigido.
- **`jsdom` instalado** em `tests/node_modules` (ignorado pelo git, como o `.gitignore` já previa). Os 3 testes de interface passaram a rodar.
- **Modo escuro do editor (achado pelo `editor_ui_check`):** os comandos "Modo escuro" não mudavam nada que o teste enxerga; agora mostram um aviso ("Modo escuro ligado.") como os outros liga/desliga. Essa falha vinha de uma mudança minha anterior à auditoria (commit `eadf034`).
- **EDT-003:** as 101 cores fixas do `editor.css` viraram tokens; `#pe.pe-dark` redefine cada uma pelo mesmo cálculo do filtro antigo (inverter 92% + girar 180°). O filtro saiu e o visual escuro ficou igual.
- **Servidor de teste** (`auditoria-teste` no `.claude/launch.json`, porta 8095, dados numa pasta temporária) com DXFs gerados: importação, encaixe, exportação, relatório, CNC com caminhos, simulação, Planejamento aberto, produto com peças, editor com alteração e preset salvo foram vistos e conferidos.
- **Achados no servidor de teste, corrigidos:** IMP-001 ("Aplicar aos marcados" deixou de ser primário), ENC-004 ("Calculando o encaixe…" no centro durante o cálculo), EXP-003 ("Todas" e "Nenhuma" juntos).
