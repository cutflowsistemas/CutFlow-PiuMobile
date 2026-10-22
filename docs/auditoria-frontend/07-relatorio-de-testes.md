# 07 · Relatório de testes

## Linha de base (20/10/2026, antes de qualquer alteração)

| Teste | Tipo | Resultado |
|---|---|---|
| `py -m unittest discover -s tests -p "test_*.py"` | executado | 133 testes, OK (68 s) |
| `node tests/sketch_check.js` | executado | OK |
| `node tests/qr_check.js` | executado | OK |
| `node tests/sim_check.js` | executado | OK |
| `node tests/e2e_jsdom.js` | **não executado** | falta o pacote `jsdom` |
| `node tests/editor_e2e.js` | **não executado** | falta o pacote `jsdom` |
| `node tests/editor_ui_check.js` | **não executado** | falta o pacote `jsdom` |
| Console e rede nas 6 telas, 3 larguras (Playwright) | executado, só leitura | nenhum erro de console, nenhuma requisição falha, nenhuma resposta ≥ 400 (segunda rodada de captura) |
| Abrir e cancelar a confirmação de exclusão de produto | executado | modal abre com texto do produto; foi cancelado, nada excluído |
| Ligar e desligar o modo Edição do produto | executado | volta ao estado inicial (desligado) no fim |
| Abrir e fechar o Editor de Peças sem alterar | executado | fecha sem pedir confirmação |
| Acessibilidade automática (axe) | **não executado** | não há axe no projeto; proposto para o lote 9 |
| Operações de escrita (importar, encaixar, salvar preset, excluir) | **não executado** | só com dados descartáveis; ver `08-pendencias-e-limitacoes.md` |

## Lote 1 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| `py -m unittest discover -s tests -p "test_*.py"` | executado | 133 testes, OK |
| `sketch_check`, `qr_check`, `sim_check` | executado | OK |
| `e2e_jsdom`, `editor_e2e`, `editor_ui_check` | **não executado** | falta `jsdom` |
| `#go` primário por tela (Playwright) | executado | só Encaixar e Exportar; primeira carga sem `pri` |
| CNC sem encaixe | executado | rótulos visíveis, "Encaixe primeiro", motivo em `#cMsg` |
| Switch Edição desligado → ligado → desligado | executado | 312 controles desabilitados → 0 → 312; faixa visível só desligado; termina desligado |
| Tab e Shift+Tab no `#ask` (8 teclas) | executado | foco sempre dentro do modal; Escape fecha |
| Console e rede | executado | nenhum erro, nenhuma resposta ≥ 400 |
| Capturas `depois/` | executado | `cnc-1440`, `produtos-1440`, `produtos-aberto-edicao-desligada-1440`, `produtos-aberto-edicao-ligada-1440` |

## Lote 2 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| Testes com `jsdom` | **não executado** | falta `jsdom` |
| Capturas `depois/` 1440, 1280, celular (6 telas + produto aberto + menu recolhido + exclusão) | executado | sem quebra de layout; aspas curvas na confirmação; console e rede sem erro |
| `grep` de `font-size:Npx` e `border-radius:Npx` no `index.html` | executado | 0 ocorrências |

## Lote 3 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| Testes com `jsdom` | **não executado** | falta `jsdom` |
| Capturas `depois/` nas 3 larguras | executado | frase própria em Presets e Exportar; totais no painel de Produtos (5 · 200 · 468) e Planejamento (8 · 7 planejados · 1 encaixado); celular com "Planejar" e "CNC" e lista de peças antes do painel; Encaixar no celular igual ao antes |
| Console e rede | executado | nenhum erro |

## Lote 4 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| Testes com `jsdom` | **não executado** | falta `jsdom` |
| Recolher e expandir os 2 blocos de material | executado | `aria-expanded` false → volta a true; resumo com chapa, espaço e margem; nenhum bloco recolhido no fim |
| Valor inteiro em todos os selects visíveis do painel Encaixar (1280) | executado | 8 de 8 cabem |
| `#remMode` em Exportar (1280) | executado | cabe |
| Selects de giro com menu recolhido (1440) | executado | 0 cortados |
| Capturas `depois/` nas 3 larguras | executado | sem erro de console |

## Lote 5 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| Testes com `jsdom` | **não executado** | falta `jsdom` |
| Busca sem resultado → "Limpar busca" | executado | campo vazio, 5 cards de volta, foco no campo |
| Marcas do Planejamento | executado | P3·2 (cópia), P7, P6, P5, P4, P3, PL·2, PL: nenhuma repetida |
| Capturas `depois/` nas 3 larguras | executado | sem erro de console |

## Lote 6 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| Testes com `jsdom` | **não executado** | falta `jsdom` |
| Legenda da CNC sem encaixe | executado | oculta |
| Legenda da CNC com caminhos | **não executado** | exige encaixe; ver 08 |
| Presets: lista visível sem rolar em 1440 | executado | COMP15 e MDF 18 visíveis no topo do painel |
| Capturas `depois/` nas 3 larguras | executado | sem erro de console |

## Lote 7 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| `editor_ui_check`, `editor_e2e` | **não executado** | falta `jsdom` |
| Abrir o editor sem alterar e fechar | executado | atalhos inteiros com `title`; toast dentro do desenho, 12 px do canto; fecha sem pedir confirmação; edição do produto desligada no fim |

## Lote 8 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| Testes com `jsdom` | **não executado** | falta `jsdom` |
| `prefers-reduced-motion: reduce` | executado | animação `none`, transição 0 s nos cards |
| Sem reduced-motion | executado | modal com `pop` 0,2 s; transições dos cards 0,2 s |
| Capturas `depois/` nas 3 larguras | executado | sem erro de console |

## Lote 9 (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| Testes com `jsdom` | **não executado** | falta `jsdom` |
| Nome acessível dos controles visíveis (6 telas × 2 larguras) | executado | 0 sem nome |
| Rolagem horizontal (6 telas × 2 larguras) | executado | nenhuma |
| Alvos abaixo de 40 px no celular | executado | 18 antes → 0 depois |
| Foco visível (15 Tabs em Produtos, 1440) | executado | todos com indicação |
| axe | **não executado** | não está no projeto; instalar exige aprovação |
| Contraste medido por ferramenta | **não executado** | só cálculo manual do badge "Planejado" (≈5:1) |

## Lote 10 · pendências (20/10/2026)

| Teste | Tipo | Resultado |
|---|---|---|
| Python, sketch/qr/sim | executado | 133 OK; OK |
| `editor_ui_check` | executado | 198 ok, 0 falha (antes da correção do Modo escuro: 196 ok, 2 falhas) |
| `editor_e2e` | executado | 55 PASS, 1 FAIL "importação no produto grava src no servidor": **já falhava** em `5167a83`, antes desta sessão |
| `e2e_jsdom` | executado | 20 ou 21 PASS conforme a rodada; o FAIL "página carrega e conecta ao servidor: gravando…" depende de tempo e **já falhava** em `5167a83`. Uma rodada sob carga deu 0 PASS; repetida, voltou ao normal |
| Os 3 testes em `cfe0700` (antes dos lotes) | executado | as mesmas falhas: nenhuma veio dos lotes |
| Servidor de teste: importar 2 DXFs, revisar, encaixar, exportar, prévia do relatório, CNC, simulação 2D | executado | tudo funcionou; 8 formatos de exportação habilitados; legenda da CNC visível com caminhos; simulação fecha com Escape |
| Servidor de teste: calculando | executado | centro mostra "Calculando o encaixe…"; depois, 1 chapa e "Pronto." |
| Servidor de teste: editor com alteração | executado | pede "Salvar e fechar / Descartar e fechar / Cancelar"; descartado |
| Servidor de teste: salvar preset | executado | destaque aparece e some em menos de 1 s |
| Editor em modo escuro | executado | `filter: none`; fundo e estados com as cores escuras |

## Acessibilidade com axe (21/10/2026)

`axe-core` 4.10.2 instalado em `tests/node_modules` (ignorado pelo git), injetado pelo Playwright num contexto com `bypassCSP` (o CSP do app bloqueia script inline, como deve). Regras WCAG 2.0 A/AA e 2.1 AA, incluindo contraste de cor.

| Onde | Resultado |
|---|---|
| 6 telas × 1440 e celular, dados reais (só leitura) | 1 violação: `aria-prohibited-attr` em `#xSheets` (`aria-label` num `div` sem papel). Corrigido com `role="group"`; repetido: 0 |
| 6 telas × 1440 e celular, servidor de teste com encaixe pronto (Exportar liberado, CNC com caminhos) | 0 |
| Editor de Peças, claro e escuro | 0 |
| Python | 133 OK |
| `e2e_jsdom` | 1ª rodada: 0 PASS (a página não carregou a tempo no jsdom; já tinha ocorrido 1 vez antes). Repetido 3 vezes: 21/0, 20/1, 20/1, sempre só a falha antiga "gravando…". Instabilidade registrada no card de sessão das falhas antigas |
