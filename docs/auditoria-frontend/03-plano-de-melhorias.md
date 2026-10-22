# 03 · Plano de melhorias

Ao retomar: ler esta tabela e continuar pelos itens com status **planejado**. Plano aprovado em 20/10/2026. Todos os itens implementados e validados em 20/10/2026, inclusive no servidor de teste. Aberto: só o que está em 08-pendencias.

## Status por módulo (20/10/2026)

Contagens tiradas dos registros abaixo. "Telas" conta telas e estados distintos encontrados; "Auditadas" conta só as vistas no navegador.

| Módulo | Telas | Auditadas (visual) | Problemas | P0/P1/P2/P3 | Implementados | Validados | Bloqueios |
|---|---|---|---|---|---|---|---|
| Global | 4 (menu expandido, recolhido, celular, topo) | 4 | 9 | 0/3/5/1 | 9 | 9 | — |
| Produtos | 4 (lista, busca vazia, aberto, exclusão) | 4 | 4 | 0/1/2/1 | 4 | 4 | — |
| Planejamento | 2 (lista, aberto) | 2 | 2 | 0/0/1/1 | 2 | 2 | — |
| Encaixar | 3 (vazio, calculando, resultado) | 3 | 4 | 0/0/4/0 | 4 | 4 | — |
| Exportar | 2 (bloqueado, liberado) | 2 | 3 | 0/0/2/1 | 3 | 3 | — |
| Usinagem CNC | 3 (vazio, caminhos, simulação) | 3 | 2 | 0/1/1/0 | 2 | 2 | — |
| Presets | 1 | 1 | 1 | 0/0/1/0 | 1 | 1 | — |
| Importar | 2 (arquivos, revisão) | 2 | 1 | 0/0/1/0 | 1 | 1 | — |
| Editor de Peças | 2 (editor, fechar com alteração) | 2 | 3 | 0/0/2/1 | 3 | 3 | — |
| Relatório (modal) | 1 | 1 | 0 | — | 0 | 0 | — |
| **Total** | **24** | **24** | **29** | **0/5/19/5** | **29** | **29** | |

Nenhum P0 encontrado: todo modal visto fecha (botão e Escape), nenhuma operação ficou bloqueada.

## Registros

Campos: ID · onde · problema e evidência (detalhe em `02-auditoria-visual.md`) · impacto · risco funcional · proposta · prioridade · critério de aceitação · validação · status.

| ID | Onde | Problema (evidência) | Impacto | Risco | Proposta | Pri. | Aceitação | Validação | Status |
|---|---|---|---|---|---|---|---|---|---|
| PRO-001 | `app.js:1907-1961`, CSS de `.part` | Trava "Editar" num checkbox; campos `disabled` sem aparência de bloqueado (`produtos-aberto-edicao-desligada-1440.png`) | Usuário tenta digitar e nada acontece | Baixo: mesmo `<input id="prodEdit">`, mesmo `change` | Mostrar o checkbox como **switch** (`role="switch"`, tabela 8.2: efeito imediato) com texto "Edição desligada/ligada"; faixa "Somente leitura: ligue Edição para mudar quantidades" quando desligado; estilo `:disabled` visível nos campos | P1 | Desligado: campos com fundo e cursor de bloqueado e faixa visível; ligar/desligar altera `PR.edit` como hoje | Captura antes/depois; teste manual ligando e desligando; `e2e_jsdom` quando `jsdom` existir | validado |
| CNC-001 | `index.html:619` | `#cGroup`/`#cSheet` sem rótulo visível e vazios (`cnc-1440.png`) | Não se sabe o que escolher | Baixo: só marcação | Rótulos visíveis "Material" e "Chapa"; opção vazia "Encaixe primeiro" desabilitada quando não há chapas | P1 | Rótulos visíveis em 1280 e 1440; mesmo `id`, mesmos valores | Captura; leitura da árvore de acessibilidade | validado |
| GLB-004 | `app.js:522-523` | Sem trap de foco nos 4 modais | Teclado sai do modal | Baixo: só adiciona tratamento de Tab | Trap de Tab no `showModal`/`hideModal` existentes, com `inert` no `.app` enquanto aberto | P1 | Tab e Shift+Tab ficam dentro do modal; Escape continua fechando; foco volta ao botão de origem | Teste com teclado em `#ask` e `#modal` | validado |
| GLB-009 | `index.html` estilos de `button:disabled` | Desabilitado sem motivo e com pouco contraste (`cnc-1440.png`, `export-1440.png`) | Usuário não sabe o que falta | Baixo | Um estilo de desabilitado (opacidade fixa + cursor) e motivo visível perto do grupo ("Encaixe as peças para gerar G-code") reaproveitando os textos já existentes | P1 | Todo grupo desabilitado tem uma frase de motivo a até 1 linha de distância | Captura nas 3 telas | validado |
| GLB-001 | `#go` em `index.html` | Duas primárias competindo (`produtos-1440.png`) | Hierarquia confusa | Médio: hábito do usuário com o botão | "Encaixar" do topo continua no mesmo lugar e com a mesma ação; fica primário só em Encaixar e Exportar; nas demais telas usa a variante secundária | P1 | 1 primária por tela; `#go` faz o mesmo que hoje | Captura das 6 telas; clique em Encaixar a partir de Produtos | validado |
| GLB-002 | `#stage` vazio | Estado vazio do Encaixar em Presets/Exportar (`presets-1440.png`) | Mensagem sem sentido | Baixo | Texto do estado vazio por tela (Presets: "Os presets definem chapa, espaço e margem por material."; Exportar: "Encaixe as peças para liberar a exportação.") | P2 | Cada tela mostra a sua frase | Captura | validado |
| GLB-003 | `aside` | Painel vazio de 380 px nas listas | Menos cards por linha | Médio: muda área visível | Com nada aberto, painel mostra resumo útil existente (totais da base) ou nasce recolhido nas listas; botão de painel continua igual | P2 | Nenhum painel exibe só a frase "Abra um…" em 1440 | Captura | validado |
| GLB-005 | `:root` em `index.html` | 14 tamanhos de fonte, raios soltos | Inconsistência | Baixo | Tokens de tipo, raio e movimento (ver `05-design-system.md`) e troca dos valores soltos | P2 | Só tamanhos da escala em `index.html`; raios via token | grep de `font-size:` e `border-radius:` | validado |
| GLB-007 | barra do celular | "Planeja…", "Usinage…" (`encaixe-celular.png`) | Rótulo ilegível | Baixo | Rótulos curtos só no celular: "Planejar", "CNC" (texto completo segue no `aria-label`/`data-tip`) | P2 | Nenhum rótulo cortado em 390 px | Captura celular | validado |
| GLB-008 | layout ≤760 px | Painel antes da lista e cabeçalho duplicado (`produtos-aberto-celular.png`) | Rolagem extra até as peças | Médio: ordem de layout | No celular, conteúdo antes do painel; um só cabeçalho do produto | P2 | Primeira peça visível sem rolar em 390×844 | Captura celular | validado |
| GLB-006 | textos em `app.js`/`index.html` | Aspas retas | Acabamento | Baixo | Trocar por “ ” | P3 | Nenhuma `"` dentro de texto visível | grep | validado |
| PRO-002 | `.pcard` | Card alto, "Abrir →" fraco, lixeira colada (`produtos-1440.png`) | Ação principal pouco clara | Baixo | Card inteiro abre (já é botão), altura menor, "Abrir" como botão discreto, lixeira separada à direita com área de 40 px | P2 | 3 colunas em 1440 com painel aberto; lixeira continua visível | Captura | validado |
| PRO-003 | grade de `.part` | "Giro padrã" cortado (`menu-alternado-1440.png`) | Valor ilegível | Baixo | `grid-template-columns: repeat(auto-fill, minmax(260px, 1fr))` | P2 | Nenhum select cortado em 1280 e 1440, menu aberto ou recolhido | Captura | validado |
| PRO-004 | estado vazio da busca | Falta "Limpar busca" (`produtos-busca-vazia-1440.png`) | Clique a mais | Baixo | Botão "Limpar busca" na mensagem | P3 | Clique limpa e volta a lista | Teste manual | validado |
| PLA-001 | `.badge` de status | "Planejado" pouco contraste (`planejamento-1440.png`) | Status difícil de ler | Baixo | Badges com borda e texto em tokens de estado | P2 | Contraste ≥ 4,5:1 | Medição no navegador | validado |
| PLA-002 | `.pcard-mark` | Iniciais repetidas | Marca não distingue | Baixo | Mostrar o número final do nome (P3, P3·c) ou cor por planejamento já existente | P3 | Dois cards nunca com a mesma marca | Captura | validado |
| ENC-001 | `gmCard` `app.js:981` | Valores do preset com cara de desabilitado | Dúvida se dá para mudar | Baixo | Valor do preset como texto com unidade + botão "Editar" (já existe) | P2 | Bloqueado lê como "do preset", não como erro | Captura | validado |
| ENC-002 | painel Encaixar | Opções gerais abaixo da dobra | Rolagem | Médio | Blocos de material recolhíveis com resumo (chapa · espaço · margem) | P2 | Rotação e tempo visíveis em 1280×800 com 2 materiais recolhidos | Captura | validado |
| ENC-003 | `index.html` linha de `#nStart`/`#nDir` | "Canto inferior esquer…" e "Colunas (avança no c…" cortados em 1280 (`depois/encaixe-recolhido-1280.png`); achado durante o lote 4 | Valor ilegível | Baixo | Os dois selects em linhas próprias (`.row.row-1`) | P2 | Todos os selects do painel Encaixar mostram o valor inteiro em 1280 | Medição do texto no Playwright | validado |
| EXP-001 | `index.html:500-537` | Formatos bloqueados confusos, checkboxes desalinhados (`export-1440.png`) | Estado pouco claro | Baixo | Selecionado só aparece quando habilitado; checkboxes na mesma linha de base | P2 | Sem destaque em botão desabilitado | Captura | validado |
| EXP-002 | `#remMode` | "Corte em L (degrau" cortado | Valor ilegível | Baixo | Linha própria para o select ou largura mínima | P2 | Valor inteiro visível em 1280 | Captura | validado |
| IMP-001 | `app.js` revisão de importação | "Aplicar aos marcados" e "Importar" eram primários (`depois/importar-revisao-1440.png`); achado no servidor de teste | Duas ações competindo | Baixo | "Aplicar aos marcados" como secundário | P2 | 1 primária no modal | Captura | validado |
| ENC-004 | `app.js` estado vazio do `#stage` | Durante o cálculo o centro dizia "Peças prontas para encaixar." (`depois/encaixe-calculando-1440.png`) | Parece que nada está acontecendo | Baixo | "Calculando o encaixe…" enquanto `NEST.busy` | P2 | Texto certo durante e depois do cálculo | Playwright no servidor de teste | validado |
| EXP-003 | `app.js` cabeçalho das chapas em Exportar | "Todas" e "Nenhuma" quebravam em linhas diferentes | Par separado | Baixo | Os dois botões num grupo (`.xsh-act`) | P3 | Sempre juntos | Captura | validado |
| CNC-002 | legenda CNC | Legenda solta no vazio | Ruído | Baixo | Legenda só com caminhos desenhados, na barra do quadro | P2 | Estado vazio sem legenda | Captura | validado (com caminhos no servidor de teste) |
| PRE-001 | `index.html:584-615` | Importação, presets e rede no mesmo bloco | Difícil achar | Médio: ordem de seções | Três seções com título: Leitura de arquivos · Presets salvos (lista primeiro) · Novo preset; Acesso pela rede continua onde está | P2 | Lista de presets visível sem rolar em 1440 | Captura | validado |
| EDT-001 | `editor/editor.css` `.pe-tabs` | Atalhos cortados | Texto cortado | Baixo | `text-overflow: ellipsis` e título com a lista completa | P2 | Sem corte seco | Captura | validado |
| EDT-002 | `.pe-toast` | Toast cobre a peça | Cobre geometria | Baixo | Toast no canto inferior esquerdo do canvas | P2 | Toast não cobre o centro | Captura | validado |
| EDT-003 | `#pe` | Editor claro em app escuro | Contraste entre telas | Médio: ~100 cores fixas | Tokens escuros próprios no lugar do filtro; padrão segue o app | P3 | Sem filtro CSS; estados azul/preto/vermelho legíveis | Captura e `editor_ui_check` | validado |

## Ordem de implementação proposta

1. **Lote 1 · P1 de clareza e teclado:** PRO-001, CNC-001, GLB-004, GLB-009, GLB-001.
2. **Lote 2 · Tokens:** GLB-005 (tipo, raio, movimento, foco), GLB-006.
3. **Lote 3 · Layout global e navegação:** GLB-002, GLB-003, GLB-007, GLB-008.
4. **Lote 4 · Formulários e seletores:** PRO-003, ENC-001, ENC-002, ENC-003, EXP-001, EXP-002.
5. **Lote 5 · Listas:** PRO-002, PRO-004, PLA-001, PLA-002.
6. **Lote 6 · CNC e Presets:** CNC-002, PRE-001.
7. **Lote 7 · Editor:** EDT-001, EDT-002, EDT-003.
8. **Lote 8 · Microinterações** (seção de movimento do design system).
9. **Lote 9 · Celular e acessibilidade:** revisão geral em 390 px e checagem com axe.
10. **Regressão completa** e capturas `depois/`.

Um commit por lote.
