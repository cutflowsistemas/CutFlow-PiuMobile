# 02 · Auditoria visual e de usabilidade

Capturas em `screenshots/antes/` (Playwright, 20/10/2026): 1440×900, 1280×800 e celular 390×844, sobre o servidor local com os dados reais do usuário, **somente leitura** (nenhum salvamento, importação ou exclusão; a confirmação de exclusão foi aberta e cancelada). Na segunda rodada de captura não houve erro de console, requisição falha nem resposta HTTP ≥ 400.

Evidência: **[E]** código · **[V]** visto no navegador · **[T]** operação executada e conferida.

## Classificação das telas por tipo de operação

| Tela | Tipo | Observação |
|---|---|---|
| Produtos (lista) / Planejamento (lista) | Listagem/consulta | busca → (filtros só no Planejamento) → cards |
| Produto aberto | Cadastro/edição em grade | 1 card por peça, edição em linha, trava "Editar" |
| Planejamento aberto | Cadastro/edição | não capturado (pendente, ver 08) |
| Encaixar | Operação técnica | parâmetros à direita, resultado no centro |
| Exportar | Operação técnica + fluxo dependente | bloqueada até existir encaixe |
| Usinagem CNC | Operação técnica | parâmetros de máquina e ferramentas |
| Presets | Configurações | mistura importação, presets e rede |
| Editor de Peças | Operação técnica (CAD) | layout próprio, tema claro |

## Achados por área

### Global (layout, navegação, componentes)

- **GLB-001 · Duas ações primárias competindo** [V] `produtos-1440.png`, `planejamento-1440.png`, `cnc-1440.png`: o botão "Encaixar" do topo (`index.html` `#go`) é primário e cheio em todas as telas, e cada tela tem a sua primária ("Novo produto", "Novo planejamento", "Gerar G-code"). Em Produtos o olho vai para duas ações do mesmo peso.
- **GLB-002 · Estado vazio fora de contexto** [V] `presets-1440.png`, `export-1440.png`: Presets e Exportar mostram no centro "Peças prontas para encaixar. Ajuste material, espessura e quantidade e clique em Encaixar." Em Presets a mensagem não tem relação com a tela.
- **GLB-003 · Painel direito vazio ocupando 380 px** [V] `produtos-1440.png`, `planejamento-1440.png`: com nada selecionado o painel só diz "Abra um produto para ver e editar as peças." A lista fica com 2 colunas onde caberiam 3.
- **GLB-004 · Modais sem foco preso** [E] `app.js:522-523`: `showModal` leva o foco para dentro e `hideModal` devolve, e Escape fecha (`app.js:1442`), mas não há trap de Tab: o foco sai do modal para a página escurecida. Vale para `#modal`, `#ask`, `#impModal`, `#simModal`.
- **GLB-005 · Escala tipográfica e raios fragmentados** [E] `index.html`: 14 tamanhos de fonte em uso (11 · 11,5 · 12 · 12,5 · 13 · 14 · 15 · 16 · 17 · 18 · 19 · 20 · 22 · 24 px) e raios 0, 3, 4, 6, 8, 12, 99 px e 50%, parte fora dos tokens `--r`/`--r2`.
- **GLB-006 · Aspas retas no texto** [V] `produtos-confirmar-exclusao-1440.png` ("teste 01"), `export-1440.png` ("Todas em um arquivo"), `encaixe-1440.png` (preset "COMP15").
- **GLB-007 · Rótulos cortados na barra do celular** [V] `encaixe-celular.png`: "Planeja…", "Usinage…".
- **GLB-008 · Ordem das áreas no celular** [V] `produtos-aberto-celular.png`: o painel (resumo, "Duplicar produto", "Excluir produto") vem antes da lista de peças, e o cabeçalho do produto aparece duas vezes.
- **GLB-009 · Desabilitado sem motivo e com pouco contraste** [V] `cnc-1440.png` (Recalcular caminhos, Simular 2D / 3D, Gerar G-code), `export-1440.png` (8 botões de formato), `produtos-aberto-edicao-desligada-1440.png` (Importar peças, Editar peça). O motivo só aparece em Exportar, em texto amarelo no topo.

### Produtos

- **PRO-001 · Trava de edição pouco visível e campos bloqueados com cara de editáveis** [V][E] `produtos-aberto-edicao-desligada-1440.png`, `app.js:1907`, `app.js:1961`: a edição liga num checkbox "Editar" no meio do cabeçalho. Desligado, quantidade, giro, espaço e margem recebem `disabled` (`app.js:1910-1925`) mas mantêm a aparência normal; só "Editar peça" e "Importar peças" ficam apagados. A classe `.locked` posta em `#prodDetail` não tem regra CSS. Pela tabela 8.2, liga/desliga com efeito imediato pede um **switch**.
- **PRO-002 · Cards de produto altos e ação de abrir fraca** [V] `produtos-1440.png`: cada card tem ~165 px para 3 linhas de texto; "Abrir →" é um link cinza e a lixeira fica colada nele, com o mesmo peso.
- **PRO-003 · Select "Giro" cortado** [V] `menu-alternado-1440.png`: com o menu recolhido a grade passa a 5 colunas e o valor vira "Giro padrã". Os rótulos "Espaço entre peças (mm)" quebram em 2 linhas.
- **PRO-004 · Busca sem resultado sem atalho para limpar** [V] `produtos-busca-vazia-1440.png`: a mensagem "Nenhum produto com esse nome." aparece num card de 130 px; o único jeito de limpar é o × dentro do campo. Falta "Limpar busca" na própria mensagem.

### Planejamento

- **PLA-001 · Badge de status com pouco contraste** [V] `planejamento-1440.png`: "Planejado" em cinza sobre cinza; "Encaixado" em azul. A diferença entre os dois depende só da cor.
- **PLA-002 · Iniciais repetidas** [V] `planejamento-1440.png`: "P3" para PLANEJAMENTO-3 e PLANEJAMENTO-3 (cópia); "PL" para PLAN-LOTE-202010 e PlAN-LOTE-101025. A marca não ajuda a distinguir.

### Encaixar

- **ENC-001 · Valores do preset parecem desabilitados** [V] `encaixe-1440.png`: "Espaço entre peças" e "Margem da chapa" vêm do preset em `readonly` (`app.js:981`) com o mesmo visual de campo apagado; o botão "Editar" ao lado é a única pista.
- **ENC-002 · Painel longo, opções gerais abaixo da dobra** [V] `encaixe-1440.png`: com 2 materiais, "Rotação" já está no limite da tela e tempo/opções ficam abaixo; os blocos de material não recolhem.

### Exportar

- **EXP-001 · Grade de formatos confusa quando bloqueada** [V] `export-1440.png`: 8 botões desabilitados; "Chapa por chapa" do EPS aparece destacado (selecionado) mesmo desabilitado. Os checkboxes "EPS com cores" e "EPS com contorno da chapa" ficam em alturas diferentes.
- **EXP-002 · Valor de select cortado** [V] `export-1440.png`: "Corte em L (degrau".

### Usinagem CNC

- **CNC-001 · Dois selects sem rótulo visível e vazios** [V][E] `cnc-1440.png`, `index.html:619`: `#cGroup` e `#cSheet` só têm `aria-label`; sem encaixe aparecem como duas caixas vazias.
- **CNC-002 · Legenda solta** [V] `cnc-1440.png`: a legenda de caminhos fica ao lado do estado vazio, sem relação com algo desenhado.

### Presets

- **PRE-001 · Três assuntos num bloco só** [V] `presets-1440.png`: "Leitura de arquivos (importação de peças)" e o formulário de novo preset estão na mesma seção recolhível; a lista de presets salvos fica abaixo da dobra.

### Editor de Peças

- **EDT-001 · Faixa de atalhos cortada** [V] `editor-1440.png`: a linha "D cota · L linha · F/F4 enquadrar · …" no fim da faixa de abas termina cortada, sem reticências.
- **EDT-002 · Toast sobre o desenho** [V] `editor-1440.png`: o aviso "Peça sem esboço…" fica no centro inferior do canvas, em cima da geometria.
- **EDT-003 · Tema claro dentro de um app escuro** [V] `editor-1440.png`: o editor abre claro; o "Modo escuro" existe mas é opção, e é feito por filtro de inversão.

### Verificado e sem problema

- Confirmação de exclusão [V] `produtos-confirmar-exclusao-1440.png`: diz o que acontece e como recuperar, Cancelar à esquerda e "Excluir produto" destrutivo à direita.
- Rótulos [E]: todos os `input`/`select` do `index.html` têm `<label>` envolvendo ou `aria-label`; todos os `button.icon` do HTML têm `aria-label`.
- Movimento [E]: nenhuma `transition: all`; animações em `transform`/`opacity`; `prefers-reduced-motion` desliga tudo (`index.html:402`).
- Estado vazio da CNC [V]: explica o motivo e oferece "Ir para Encaixar".
- Alterações não salvas [E]: `beforeunload` avisa quando há gravação pendente (`app.js:147`).
