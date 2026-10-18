# Plano de melhorias do encaixe — 18/10/2026

Escopo: os 11 pedidos de 18/10. Nada implementado ainda. Ordem pensada para que cada fase sirva de base à seguinte. Regra da casa: o motor Rust é sempre a primeira opção; `nest.py` acompanha (teste de paridade) e o motor do navegador recebe só o que for barato.

## 0. Diagnóstico do espaço entre peças (feito)

Medido no motor Rust com retângulos 30×20, giro fixo, margem 0:

| Resolução | Espaço pedido | Menor folga real | Margem real (pedida 0) |
|---|---|---|---|
| 2 mm | 0 | **2** | 0 |
| 2 mm | 2 | **4** | 0 |
| 2 mm | 4 | **6** | **2** |
| 1 mm | 0 | **1** | 0 |
| 1 mm | 2 | **3** | 1 |

Causas (as mesmas em `motor/src/main.rs` e `nest.py`):

1. **Célula a mais em toda peça.** `build_mask` marca a célula que o contorno toca com `floor(x / cs)`; um lado que cai exatamente na divisa (x = 30, cs = 2) marca a célula 15, que já é a vizinha. A peça de 30 mm ocupa 16 células = 32 mm. Resultado: folga real = pedida + 1 célula, sempre. Espaço 0 nunca existe.
2. **A folga come a margem.** A máscara é dilatada por `r` células e a posição só vale com a máscara dilatada inteira dentro da chapa; a peça fica `r·cs` mm mais longe da borda do que a margem pede.
3. **Grade.** Toda posição é múltiplo de `cs`, e com giro livre a etapa 1 usa grade de 4 mm. Peça girada tem a máscara "em escada", que soma até mais 1–2 células por lado. É o que se vê na imagem: trapézios tortos com folgas desiguais.

## Fase 1 — Espaço exato (base de tudo) — FEITA em 18/10

Itens 1 a 6 feitos no Rust e no `nest.py`. O motor do navegador recebeu só os itens 1 e 2, sem a compactação. Medido depois: a folga real é igual à pedida (0, 0,5, 2 e 3 mm) e a margem também, com peça girada e com furo, sem sobreposição. A tela mostra "folga medida" e "margem" e avisa se a folga ficar abaixo do pedido. Testes: 84 aprovados. `tests/e2e_jsdom.js` não rodou, porque esta máquina não tem `jsdom`.

1. Corrigir a borda da célula: o fim do intervalo usa `ceil(x / cs) - 1` (ou `floor((x - ε) / cs)`), não `floor(x / cs)`. Rust e Python iguais.
2. Margem: a parte dilatada da máscara pode passar da área útil; a checagem de "cabe na chapa" usa a máscara sem dilatação. Margem real = margem pedida.
3. **Compactação vetorial no fim** (nova etapa 3 do `nest_group`): na melhor solução, cada peça, na ordem de colocação, desliza para o canto de início (eixo principal, depois o outro, repetindo enquanto mover) até encostar a exatamente `espaço` mm de outra peça ou da margem. Distância exata polígono–polígono (segmento contra segmento, com caixa envolvente para descartar pares). Não muda a ordem nem a chapa de nenhuma peça, só aproxima.
4. Resolução 0,5 mm na lista (hoje mínimo 1 no `<select>`; `app.js` já aceita 0,5).
5. **Conferência na saída:** o motor mede a menor folga real entre peças e até a borda e devolve no resultado; a tela mostra "folga mínima medida: 2,00 mm". Se ficar abaixo do pedido (erro), o encaixe é recusado com aviso, como o EPS já faz.
6. Testes: `test_part_gap.py` passa a exigir folga real **igual** à pedida (± 0,05 mm) para 0, 0,5, 2 e 4 mm, com peça reta, girada 37° e com furo; margem idem. Paridade Rust × Python na ordem fixa continua igual (a compactação roda depois).

## Fase 2 — Ajustes rápidos de tela — FEITA em 18/10

Os itens 2.1 a 2.4 foram feitos e conferidos no navegador. O mover com o botão do meio (2.4) ficou de fora: a chapa ampliada rola pelas barras.

### 2.1 Espaço e margem no preset, com trava no encaixe
- Hoje o preset já grava `gap` e `mar`, mas eles saem dos campos de Encaixar, invisíveis no formulário do preset. Passam a ser campos do próprio formulário (Presets).
- **Mudado em 18/10, a pedido.** Espaço e margem ficam dentro do cartão da chapa de cada material, em Encaixar. Vêm do preset da chapa: o escolhido em "Chapa padrão" ou o do mesmo material e espessura. Ficam travados; o botão **"Editar"** libera valores só deste encaixe e **"Voltar ao preset"** desfaz. Material sem preset tem os campos livres. Material novo já entra com a chapa do preset dele. Cada peça leva para o motor os valores da sua chapa, e o ajuste manual, a sobra e o reencaixe usam os mesmos. Os campos gerais antigos e a caixa "Alterar espaço e margem" saíram.
- O encaixe salvo grava se houve alteração (`opt.override`), e o relatório mostra "espaço 3 mm (preset: 4 mm)".

### 2.2 Trava de edição em Produtos
- No produto aberto, caixa **"Editar"** desligada por padrão. Desligada: quantidade, giro, espelhar, material, espessura, espaço, margem, nome, importar e excluir ficam desabilitados. Ligada: libera tudo. Volta a desligar ao sair do produto.
- É proteção contra clique acidental (só na tela), não controle de acesso.

### 2.3 Escolher as chapas a exportar
- Na exportação, lista de chapas por material (Chapa 1, 2, 3… com miniatura, nº de peças e aproveitamento), cada uma com caixa; "Todas" e "Nenhuma". EPS, DXF, DWG, SVG e "todas em um arquivo" usam só as marcadas. O nome `NN-…` mantém o número da chapa no plano de corte (não renumera).

### 2.4 Zoom com a roda do mouse
- Roda sobre uma chapa = zoom centrado no cursor (pelo `viewBox` do SVG, sem perder nitidez). Arrastar com o botão do meio (ou espaço + arrastar) = mover. Duplo clique = ajustar. Fora das chapas a página rola normal. Os botões +/− atuais continuam.

## Fase 3 — Lado de início do encaixe — FEITA em 18/10 (junto com a 4.1)

Ficou no `engine.py` (`orient`), valendo para os dois motores sem mexer neles: a chapa e as peças são espelhadas ou têm os eixos trocados na entrada, e o resultado é desfeito na saída. O motor do navegador ignora as três opções. Teste: `tests/test_orient.py`.

- Nova opção em Encaixar: **canto de início** (inferior esquerdo, superior esquerdo, inferior direito, superior direito) e **sentido** (preencher em colunas: da esquerda para a direita; ou em linhas: de cima para baixo).
- Motor: o critério de posição troca a chave `[direita, y]` por `[topo, x]` no sentido em linhas; o canto é feito espelhando as coordenadas da chapa na entrada e na saída (a peça volta à orientação original, então o veio e o "sem espelhar" continuam valendo). A compactação da Fase 1 desliza para o mesmo canto.
- Gravado no preset e no encaixe salvo.

## Fase 4 — Peças paralelas e corte comum

Dois liga/desliga separados:

### 4.1 Peças paralelas (alinhadas)
- O giro de cada peça fica limitado aos ângulos em que o lado mais longo do contorno fica paralelo a uma borda da chapa (0/90/180/270 a partir desse lado; `hull_angles` já calcula). Todas as cópias da mesma peça saem com os lados paralelos entre si. Resolve o caso da imagem (trapézios em ângulos soltos).

### 4.2 Corte comum (coincidente) — FEITA em 18/10, menos G-code

A opção "Corte comum" em Encaixar tem dois modos: laser ou faca, com distância 0, e fresa, com distância igual ao diâmetro. Os blocos são montados no `engine.py` (`blocks`/`prepare`), valem para os dois motores e são desmontados com a marca `blk`. No ajuste manual, peças do mesmo bloco usam a distância do corte comum. Na exportação, no laser a divisa sai uma vez como linha; na fresa sai a linha de centro, na camada `CORTE_COMUM`, sem compensação. O resto dos lados sai como linhas soltas no DXF/DWG, no SVG e no EPS, e o EPS confere essas linhas. Medido: 24 trapézios no laser foram de 6876 para 4366 mm de corte. Corrigido em 18/10: o bloco agora tem no máximo 2 peças (o par, ou duas encostadas pelo lado maior). Os blocos do tamanho da chapa ficavam rígidos e estragavam o aproveitamento: a última chapa ia de 205 para 1555 mm, e agora fica em 185 mm. A economia de corte ficou menor que a medida acima. Fora: o G-code do `cam.py`, que ainda corta cada peça inteira. Testes: `tests/test_common.py` e `tests/test_eps.py`.
- Peças iguais são agrupadas antes do encaixe em **blocos**: a peça e a cópia girada 180° quando as duas fecham uma forma reta (trapézio + trapézio invertido = paralelogramo/retângulo), repetidas em linhas e colunas encostadas. O bloco entra no motor como uma peça só; no fim é desmontado de volta em peças.
- Na exportação (DXF, DWG, EPS, SVG e G-code), lados coincidentes viram uma linha só: os segmentos sobrepostos e colineares são unidos e cortados uma vez.
- **Depende da máquina (decisão pendente, abaixo):** com laser/faca a distância entre peças do bloco é 0; com fresa, é o diâmetro da fresa e o caminho passa no meio, sem compensação de raio, no `cam.py`.

## Fase 5 — Encaixe manual — FEITA em 18/10, menos "fixar e reencaixar"

**Atualização 18/10: fixar e reencaixar também feito.** A tecla F ou o botão "Fixar" marcam a peça (contorno tracejado). "Reencaixar o resto" manda as peças não fixadas, mais as da bandeja, para o motor do servidor, com as fixas no grupo (`fixed`: chapa, contorno e espaço). As chapas com fixas existem desde o começo e não somem; tanto o Rust quanto o `nest.py` ocupam a grade com as fixas e respeitam a distância delas na compactação. O `engine.py` leva as fixas aos cantos e sentidos e as devolve às chapas delas no resultado. Teste: `tests/test_pins.py`.

Feito, com a caixa "Ajuste manual" na área das chapas: selecionar, arrastar (vermelho quando invade), ímã de 12 mm (Alt desliga), bandeja, R, M, Delete, desfazer e refazer. O encaixe salvo, a exportação e o relatório usam as posições manuais. Falta "fixar e reencaixar o resto", que precisa de peças fixas no motor (Rust, `nest.py` e `engine.orient`). Mover entre chapas passa pela bandeja.

- Na chapa encaixada: clicar seleciona a peça; arrastar move; `R` gira (passo da rotação escolhida), `M` espelha (se permitido), `Delete` tira a peça.
- **Bandeja** ao lado da chapa: peça arrastada para fora da chapa vai para a bandeja; da bandeja volta para qualquer chapa. Peças que não couberam no encaixe automático também aparecem lá.
- Durante o arrasto, a peça fica vermelha quando invade outra peça, o espaço ou a margem (mesma conta exata da Fase 1); ao soltar, "encosta" na vizinha mais próxima a exatamente `espaço` mm (ímã, desliga com Alt).
- **Fixar e reencaixar o resto:** peças posicionadas à mão podem ser fixadas (cadeado); "Reencaixar" roda o motor com elas como obstáculos (o motor passa a aceitar peças fixas por chapa, que ocupam a grade antes da busca).
- Desfazer/refazer (Ctrl+Z / Ctrl+Y). O encaixe salvo guarda as posições manuais; exportação e relatório usam o que está na tela.

## Fase 6 — Chapa desenhada (formato livre) — FEITA em 18/10, sem arco nem raio

O editor tem retângulo, lado por medida e ângulo, cotas editáveis, tabela de vértices, chanfro, recortes retangulares e importação de contorno DXF/DWG/SVG. O desenho fica em `settings.sheets` e é escolhido em "Chapa padrão". O motor recebe as áreas bloqueadas (`block`), tanto no Rust quanto no `nest.py`, e a margem vale até o contorno e os recortes. O ajuste manual, a tela, o relatório, o DXF, o SVG e o EPS chapa por chapa usam o contorno real. Fora: arco e raio no canto, ímã na grade do editor e desfazer no editor. No "todas em um arquivo", a moldura continua retangular. O motor do navegador recusa chapa desenhada. Teste: `tests/test_shape.py`.

- Em Encaixar, **"Nova chapa…"** abre um editor 2D:
  - Ferramentas: retângulo por medida, linha por comprimento + ângulo (digitado, como no CAD), arco, recorte (furo/defeito da chapa) e chanfro/raio no canto.
  - **Cotas** automáticas em cada lado e editáveis: clicar na cota e digitar a medida move o vértice.
  - Tabela de vértices (X, Y) para correção fina; grade e ímã de 1/5/10 mm; desfazer.
  - Importar o contorno de um DXF também (reaproveita a importação de peças).
- A chapa é salva com nome no estoque de chapas (junto dos presets) e escolhida em "Chapa padrão" como as outras.
- Motor: a chapa deixa de ser só `w × h` e passa a ter contorno e furos opcionais; as células fora do contorno e dentro dos recortes começam ocupadas (a mesma máscara das peças). A compactação e o encaixe manual testam o contorno exato. Chapa retangular continua igual (sem custo extra).
- Exportação e relatório desenham o contorno real da chapa.

## Fase 7 — Seccionar a sobra (como no Alphacam) — FEITA em 18/10, cortes retos

Em Exportar há a opção "Seccionar a sobra": não seccionar, corte reto ou corte em L (degrau), com a sobra mínima. A linha é calculada a `espaço` mm da peça mais avançada, no sentido e a partir do canto do encaixe, e vale também depois do ajuste manual. Ela aparece na chapa e no relatório, e sai na camada `CORTE_SOBRA` do DXF/DWG, no SVG e no EPS chapa por chapa; a conferência do EPS ignora essa linha. Fora: G-code (o módulo CNC não vai no instalador), "todas em um arquivo" no SVG e no EPS, e o corte parando no contorno da chapa desenhada.

- Depois do encaixe, botão **"Seccionar sobra"** por chapa (ou em todas): calcula a área livre depois da última peça no sentido do encaixe e propõe a linha de corte a `espaço` mm da peça mais avançada; opção de corte em "L" (dois cortes) quando sobra também uma faixa lateral.
- Mostra a sobra na chapa com a medida; tamanho mínimo para guardar (ex.: 300 × 300 mm), abaixo disso vira descarte.
- A linha de corte vai para a exportação numa camada própria (`CORTE_SOBRA`) e para o G-code por último.
- A sobra pode ser **salva no estoque** como chapa (retangular ou com o contorno da Fase 6) e usada no próximo encaixe, com prioridade sobre chapa inteira (opção).

## Ordem e dependências

| Fase | Depende de | Tamanho |
|---|---|---|
| 1 Espaço exato | — | médio (motor Rust + Python + testes) |
| 2 Telas rápidas (2.1–2.4) | — | pequeno, cada item independente |
| 3 Lado de início | 1 (compactação no mesmo canto) | pequeno/médio |
| 4.1 Paralelas | — | pequeno |
| 4.2 Corte comum | 1 (espaço 0 real) e decisão da máquina | grande |
| 5 Encaixe manual | 1 (conta exata), motor com peças fixas | grande |
| 6 Chapa desenhada | 1; motor com chapa em contorno | grande |
| 7 Seccionar sobra | 3 (sentido); estoque da 6 para sobra não retangular | médio |

Sugestão de entrega: 1 → 2 → 3 + 4.1 → 5 → 6 → 7 → 4.2. Cada fase fecha com `py -3 -m unittest discover -s tests`, `node tests/e2e_jsdom.js`, `cargo build --release` e conferência no navegador.

## Decisões (18/10)

1. **Corte comum: os dois tipos de máquina.** Opção "Máquina do corte comum": laser/faca (distância 0 entre peças do bloco) ou fresa (distância = diâmetro da fresa da ferramenta escolhida, caminho no meio, sem compensação). Gravada no preset.
2. **Sobra: só cortes retos** (um corte, ou dois em "L"). Sem contorno livre.
3. **Sem estoque.** Chapa desenhada fica salva como modelo de chapa (escolhida em "Chapa padrão"), sem quantidade. A sobra seccionada sai só como linha de corte e medida na exportação e no relatório; não é guardada.
4. **Zoom: Ctrl + roda.** A roda sozinha continua rolando a lista de chapas.
