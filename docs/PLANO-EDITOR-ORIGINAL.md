# Plano de Implementação — Editor de Peças Paramétrico 2D
**Status:** proposta aprovada nas decisões de 16/10/2026, com complemento SolidCraft + CADCraft  
**Objetivo:** abrir qualquer peça de um produto, editar o desenho com a facilidade de um editor vetorial como CorelDRAW e parametrizar suas medidas com comportamento de esboço semelhante ao SolidWorks, fazendo com que o encaixe utilize imediatamente a geometria atualizada.

> **Instrução ao Claude Code:** trate este documento como a especificação consolidada. Antes de implementar, audite o repositório real e os projetos de referência. Não invente APIs nem declare recursos concluídos sem código funcional e testes. Preserve as decisões aprovadas e o contrato de dados usado pelo motor de encaixe.

## Decisões aprovadas

- **Fora do instalador:** editor opcional, como a usinagem CNC. `installer/build.ps1` não deve incluir `editor/` nem `esboco/`.
- **Referências CAD:** avaliar CADCraft e SolidCraft por meio de inspeção real do código, testes, licenças e compatibilidade. Não assumir previamente que um deles é o solver definitivo.
- **Variantes:** cada variante gerada vira um produto com nome próprio.
- **Cotas:** não entram nos arquivos de corte.
- **Unidades:** dimensões sempre em milímetros (mm); ângulos em graus.
- **Compatibilidade:** manter o formato atual dos dados de fabricação, as rotas existentes e o motor de encaixe.

---

## 1. O que o usuário poderá fazer

1. Abrir uma peça pelo fluxo **Produtos › produto › card da peça › Editar peça** e ver o desenho em um editor de tela cheia.
2. Manipular como em um editor vetorial:
   - selecionar, mover, girar, espelhar e escalar com alças;
   - editar nós, inserir/apagar nós e converter reta em arco ou arco em reta quando suportado;
   - usar snap em nó, ponto médio, centro, interseção, tangente, grade e guias;
   - mover com setas em passos configuráveis;
   - digitar posição e dimensões na barra de propriedades;
   - desfazer/refazer durante a sessão.
3. Parametrizar em 2D:
   - restrições geométricas reais;
   - cotas dirigidas que recalculam o esboço;
   - estados visuais de geometria subdefinida, totalmente definida e conflitante.
4. Criar variáveis e fórmulas por produto e reutilizá-las em várias peças.
5. Criar variantes como produtos independentes, cada uma com nome próprio e geometria recalculada.
6. Usar recursos paramétricos de marcenaria: furos, furação em linha/circular, padrões, arredondamentos, chanfros, offsets, espelhamento, rasgos, rebaixos e furos cegos.
7. Salvar e gerar `rings`, dimensões, área, furos e assinatura usando o fluxo de cálculo existente.

## 2. Estado atual do sistema e compatibilidade

A peça é salva em `data/product_<id>.json`, com `parts[]` contendo campos como `rings`, `w`, `h`, `A`, `holes`, `sig`, `pk`, `qty`, `rot`, `mirror`, `gap`, `mar`, `mat` e `th` (confirmar nomes reais no repositório antes de alterar).

- O editor deve gerar esses campos a partir do esboço e dos recursos.
- A importação atual (`parseDXF`, `bulgePts`, `arcPts`, `splinePts`) transforma curvas em pontos. Para preservar capacidade paramétrica, adicionar armazenamento das entidades de origem em importações novas e um fluxo de reconstrução assistida para peças antigas.
- `makeParts()` monta contornos, furos, rebaixos e calcula a área; `addParts()` calcula a assinatura `sig`. Reutilizar essas funções em vez de criar cálculos paralelos.
- Encaixes salvos referenciam peças por ID e guardam posições. Ao mudar uma peça, o encaixe precisa ser marcado como desatualizado.
- Módulos opcionais são servidos no padrão já usado por `cam.py`, `sim.js` e `etiquetas.js`. O editor deve seguir o mesmo mecanismo de módulos.

## 3. Modelo de dados

Adicionar `sketch` opcional por peça e `params` no produto. Uma peça sem `sketch` continua funcionando como hoje, inicialmente como geometria livre editável por nós.

Exemplo conceitual — adaptar ao formato real do repositório, sem substituir campos existentes:

```json
{
  "name": "Poltrona Lótus",
  "params": {
    "L": {"v": 600, "desc": "largura"},
    "P": {"v": 460, "desc": "profundidade"},
    "esp": {"v": 18, "desc": "espessura do material"},
    "folga": {"v": 2, "desc": "folga"},
    "r": {"v": 40, "desc": "raio"}
  },
  "variants": [
    {"id": "P", "name": "Poltrona Lótus P", "set": {"L": 520, "P": 420}, "product": "prXXXX"},
    {"id": "G", "name": "Poltrona Lótus G", "set": {"L": 700, "P": 520}, "product": "prYYYY"}
  ],
  "parts": [{
    "id": 1,
    "name": "Lateral",
    "qty": 2,
    "mat": "MDF",
    "th": 18,
    "rings": [[[0,0],[600,0],[600,460],[0,460]]],
    "w": 600,
    "h": 460,
    "A": 276000,
    "holes": 0,
    "sig": "...",
    "sketch": {
      "v": 1,
      "ents": [
        {"id": "p1", "t": "pt", "x": 0, "y": 0},
        {"id": "p2", "t": "pt", "x": 600, "y": 0},
        {"id": "l1", "t": "line", "a": "p1", "b": "p2"}
      ],
      "cons": [{"t": "horizontal", "e": ["l1"]}, {"t": "fix", "e": ["p1"]}],
      "dims": [{"id": "d1", "t": "dist", "e": ["p1","p2"], "expr": "L", "driven": true}],
      "feats": [],
      "closed": ["l1"]
    }
  }]
}
```

Regras:

- `sketch` é a fonte paramétrica da verdade. `rings`, `w`, `h`, `A`, `holes` e `sig` são derivados e recalculados ao salvar.
- `params` fica no produto para que peças compartilhem variáveis.
- `sketch.v` versiona o formato e permite migrações futuras.
- Todas as dimensões de fabricação são em mm; ângulos em graus.
- Definir IDs estáveis e referências consistentes entre entidades, restrições, cotas e recursos.
- Preservar dados antigos e realizar migrações não destrutivas.

## 4. Arquitetura proposta

```text
app.js (Produtos)
  └─ botão "Editar peça" se /api/modules informar "editor"
       └─ editor/editor.js
            ├─ viewport SVG em tela cheia (zoom/pan, alças, nós e cotas)
            ├─ ferramentas de seleção, desenho, cota, restrição e recursos
            ├─ histórico de comandos
            └─ editor/sketch.js (modelo JS, tessellation e recursos 2D)
                 └─ editor/esboco.wasm + editor/esboco.js
                      └─ crate Rust esboco/
                           ├─ adaptador para o solver escolhido
                           ├─ solve / dof / autoconstrain
                           ├─ expressões e dependências
                           └─ reconhecimento de retas/arcos
server.py / store.py
  ├─ validação de sketch e params
  ├─ /api/modules informa "editor" apenas se editor/ existir
  └─ /editor/* servido somente quando o módulo estiver disponível
```

- Não adicionar rota de gravação desnecessária: reutilizar `/api/product/<id>` após verificar o contrato real.
- Validar no servidor IDs, referências, profundidade, tamanho, números finitos e limites das expressões.
- Isolar o solver escolhido atrás de um adaptador Rust para que o modelo interno do projeto não dependa diretamente da API de terceiros.
- WASM e JS gerados devem ficar no módulo opcional; não depender de CDN.

### 4.1. Referências técnicas: CADCraft e SolidCraft

**CADCraft:** https://github.com/storytold/cadcraft  
**SolidCraft:** https://github.com/tangency-labs/solidcraft

Antes de escolher o solver:

1. Inspecionar repositórios, commits, releases, documentação, testes, limitações e licenças.
2. Confirmar nomes reais dos crates/módulos e as APIs disponíveis na versão selecionada.
3. Conferir licenças de dependências transitivas e compatibilidade com distribuição do aplicativo.
4. Verificar suporte a Rust/WASM, dependências nativas, uso de `unsafe`, desempenho e compilação offline.
5. Construir uma prova de conceito com retas, arcos, círculos, restrições, cotas, graus de liberdade, conflitos e equações.
6. Registrar a decisão em `docs/EDITOR_SOLVER_DECISION.md`, com matriz de capacidades, benchmarks, licenças e justificativa.

Avaliar no SolidCraft os módulos relacionados a esboço, geometria, documento paramétrico, engine e reconstrução incremental — incluindo os caminhos `crates/sketch`, `crates/geom`, `crates/doc` e `crates/engine` somente se existirem na versão inspecionada. Avaliar no CADCraft os componentes equivalentes a constraints, geom e doc, confirmando seus nomes e capacidades no código real.

Não presumir que o SolidCraft implementa todos os recursos listados neste documento. Não presumir que o CADCraft é automaticamente o melhor solver. Escolher por evidência técnica, não pelo nome do projeto.

**Não implementar dois solvers independentes para resolver a mesma geometria.** Usar um único solver principal e, se necessário, reutilizar operações geométricas auxiliares de outro projeto somente após avaliar compatibilidade e licença.

Fixar as dependências em commits específicos e reproduzíveis. Não seguir `main` em builds de produção. Guardar avisos de copyright e licenças exigidos em `esboco/THIRD-PARTY.md`.

### 4.2. Experiência paramétrica semelhante ao SolidWorks

A meta é reproduzir o comportamento funcional de esboço do SolidWorks o mais fielmente possível dentro do escopo 2D. Não copiar código, marcas, ícones proprietários ou recursos protegidos. A referência é o comportamento de CAD: restrições matemáticas, cotas dirigidas, equações, estados de definição, inferência e arrasto elástico.

#### Geometria e inferência

- Linha por dois pontos, linha horizontal/vertical, arco por três pontos, arco tangente, arco por centro/raio, círculo, retângulo por cantos e retângulo centralizado.
- Ranhura reta/oblonga, ponto, linha de centro e geometria de construção.
- Inferência de horizontalidade, verticalidade, coincidência, paralelismo e tangência ao desenhar.
- Mostrar pré-visualização das relações inferidas e permitir removê-las.
- Evitar restrições automáticas excessivas ou que tornem o esboço impossível de editar.

#### Restrições geométricas

Implementar e testar: coincidente, horizontal, vertical, paralela, perpendicular, tangente, concêntrica, igual, simétrica, ponto médio, colinear, ponto sobre entidade e fixa/liberar geometria. Suportar relações aplicáveis entre pontos, linhas, arcos, círculos e ranhuras.

As restrições devem atuar matematicamente sobre a geometria, não apenas mudar sua aparência.

#### Cotas dirigidas

Implementar distância horizontal, vertical e alinhada; comprimento de linha; distância entre pontos; raio; diâmetro; ângulo; comprimento de arco; abertura angular de arco; comprimento de ranhura e cotas entre centros/referências. Incluir cotas de referência que apenas medem e não dirigem o desenho.

Fluxo esperado: selecionar geometria, inserir cota, digitar valor e confirmar. Duplo clique em cota existente abre edição numérica. Ao alterar a cota, validar a expressão, resolver, conferir conflitos, atualizar geometria e dependências e registrar uma única ação no histórico.

Se a nova cota for impossível, preservar a última solução válida, indicar a causa e destacar as restrições relevantes.

#### Estado do esboço

- Azul: subdefinido.
- Preto: totalmente definido.
- Vermelho: conflito, inconsistência ou operação inválida.
- Estilo diferenciado para geometria de construção.
- Ícones de restrições e indicação de graus de liberdade restantes.
- A classificação deve vir do solver, não da contagem visual de cotas.
- Esboço totalmente definido não pode se mover ao arrastar.
- Esboço subdefinido só pode se mover nos graus de liberdade restantes.
- Diferenciar redundância de contradição geométrica sempre que o solver permitir.

### 4.3. Equações, variáveis e unidades

Exemplo de parâmetros:

| Nome | Valor | Unidade |
|---|---:|---|
| `L` | 600 | mm |
| `P` | 460 | mm |
| `esp` | 18 | mm |
| `folga` | 2 | mm |
| `r` | 40 | mm |

Expressões de exemplo: `L - 2 * esp`, `P / 2 + folga`, `r * 2` e `floor((L - 74) / 32) + 1`.

- Permitir criar, editar, renomear e excluir variáveis.
- Permitir fórmulas em cotas e recursos.
- Propagar alterações automaticamente às peças dependentes.
- Detectar ciclos, variáveis inexistentes, divisão por zero, funções fora do domínio, resultados não finitos e valores fora dos limites.
- Exibir erros junto à variável/cota correspondente.
- Estabelecer limites de tamanho, profundidade e tempo de avaliação.
- Não usar `eval` nem `Function` no JavaScript.
- Usar o avaliador do núcleo Rust selecionado ou uma camada segura equivalente.

Todas as dimensões permanecem em mm e os ângulos em graus. Definir política explícita para unidades dimensionais. Avaliar suporte a expressões tipadas, por exemplo `2 * L + 5 mm`; se o motor de expressões não suportar unidades, implementar validação dimensional ou documentar precisamente a limitação. Não permitir somar grandezas incompatíveis.

Rejeitar resultados dimensionais inválidos e comprimentos fora do intervalo permitido pelo sistema, inicialmente de 0 a 20.000 mm, salvo regra mais restritiva já existente no projeto.

### 4.4. Arrasto elástico e solução estável

- Usar a solução atual como estimativa inicial.
- Preservar as restrições.
- Preferir a solução válida mais próxima do movimento solicitado.
- Evitar saltos de configuração, inversões inesperadas de arcos e cruzamentos.
- Reverter movimentos inválidos e explicar o motivo.
- Resolver com baixa latência e sem congelar a interface.
- Consolidar o arrasto como uma ação de histórico quando o usuário soltar o mouse.
- Avaliar resolução incremental e comportamento por quadro, se suportados pelo solver escolhido.
- Medir desempenho em peças reais com até 200 entidades; definir e registrar metas objetivas.

### 4.5. Experiência semelhante ao CorelDRAW

| Ação | Comportamento |
|---|---|
| Clique / caixa de seleção | Selecionar; Shift adiciona à seleção; Alt pode selecionar por toque |
| Arrastar seleção | Mover respeitando restrições e solver |
| Alças | Escala; alternar para rotação/inclinação quando aplicável |
| F10 / ferramenta Nó | Editar nós; duplo clique insere; Delete remove |
| Setas / Shift+setas | Mover 1 mm / 10 mm, configurável |
| Barra de propriedades | X, Y, largura, altura, ângulo e raio; aceitar fórmulas seguras |
| Ctrl+Z / Ctrl+Y | Desfazer/refazer |
| Ctrl+D / Ctrl+M | Duplicar/espelhar, após confirmar compatibilidade com atalhos atuais |
| D | Ferramenta de cota, se não houver conflito com atalhos existentes |
| Snap | Nó, meio, centro, interseção, tangente, grade e guias |
| Rodinha / espaço+arrastar | Zoom/pan |
| F4 | Enquadrar peça, se compatível com os atalhos atuais |

Atalhos deverão respeitar o foco dos campos de entrada e não interceptar digitação em formulários.

### 4.6. Painel lateral

Incluir:

- Parâmetros do produto, com nome, valor e descrição.
- Seletor de variante quando aplicável.
- Botão “Aplicar a todas as peças”.
- Restrições da seleção, com possibilidade de remover.
- Lista de cotas e fórmulas.
- Estado do esboço: “Totalmente definido”, “Faltam N graus de liberdade” ou “Conflito em…”.
- Material, espessura, giro, espelho, espaço e margem, mantendo os campos existentes.
- Erros e avisos junto ao recurso ou parâmetro responsável.

## 5. Fluxo de salvar

1. Resolver o esboço com os parâmetros do produto.
2. Em produtos gerados por variante, utilizar os valores daquela variante.
3. Aplicar recursos paramétricos.
4. Tessellate: retas permanecem exatas; arcos/círculos são discretizados com erro de corda máximo de 0,05 mm.
5. Reutilizar `makeParts()` para montar contornos, furos, rebaixos e área.
6. Recalcular `sig` por meio de `addParts()` ou da função real equivalente.
7. Validar antes de gravar:
   - contorno externo fechado;
   - ausência de auto-interseções;
   - furos internos ao contorno e sem interseções inválidas;
   - peça não vazia;
   - dimensões válidas;
   - peça maior que os presets de chapa gera aviso, mas pode ser salva conforme o comportamento aprovado.
8. Gravar por `/api/product/<id>`, respeitando histórico, backup `.bak` e mecanismo atual de revisão.
9. Marcar encaixes salvos como desatualizados quando a geometria mudar.

Não salvar geometria parcial ou inválida como se fosse válida. Em caso de falha, manter os dados anteriores e apresentar a causa.

## 6. Peças existentes sem esboço

Disponibilizar duas opções:

### Editar como forma livre — Fase 1

- Editar nós do polígono.
- Mover, escalar, girar e espelhar.
- Inserir e remover pontos.
- Sem prometer cotas paramétricas para peças ainda não convertidas.

### Converter em esboço — Fase 3

1. Reconhecer retas e arcos a partir de pontos, usando ajuste de círculo por mínimos quadrados em janelas e união de segmentos colineares.
2. Usar tolerância de 0,05 mm.
3. Inferir restrições evidentes com tolerância angular de 1°.
4. Propor cotas básicas de largura, altura, raios e furos.
5. Mostrar desvio máximo entre a geometria original e a reconstruída.
6. Nunca substituir silenciosamente a geometria original. Se o desvio exceder a tolerância, avisar e manter o original.

Para novas importações, `parseDXF` deve guardar entidades de origem (`LINE`, `ARC`, `CIRCLE`, `LWPOLYLINE` com `bulge`) num campo `src`, depois de verificar a estrutura atual. `SPLINE` e `ELLIPSE` podem continuar como forma livre/polilinha na primeira versão.

## 7. Recursos 2D paramétricos para marcenaria

Preservar os parâmetros originais dos recursos sempre que possível:

- Furo por diâmetro e coordenadas.
- Furação em linha com passo, quantidade e afastamento.
- Furação circular.
- Arredondamento e chanfro.
- Offset de contorno.
- Padrão linear e circular.
- Espelhamento em linha/eixo.
- Rasgo oblongo.
- Rebaixo e furo cego, integrando as camadas existentes `REBAIXO_x` e `FURO_x`.
- Geometria de construção e referências entre entidades.

Exemplo de quantidade: `floor((L - 74) / 32) + 1`. Alterar `L` deve recalcular a quantidade, respeitando limites de fabricação.

Se um recurso falhar por geometria inválida, preservar a última solução válida e mostrar erro. Não produzir contorno autointersectado ou silenciosamente incorreto.

## 8. Variantes como produtos independentes

O produto-base mantém os parâmetros e a tabela de variantes. “Gerar variantes” cria um produto independente para cada configuração, com nome próprio, peças recalculadas, materiais, quantidades e parâmetros preservados.

Cada produto gerado armazena origem, por exemplo `base`, `variant` e `baseRev`. Se o produto-base mudar, oferecer “Atualizar variantes”.

Antes de sobrescrever uma variante, comparar diferenças e preservar modificações locais não sobrescritas sem aviso. Solicitar resolução explícita quando houver conflito.

O Planejamento não muda: cada variante é adicionada como produto comum.

## 9. Encaixes desatualizados e revisão

- Cada peça recebe ou atualiza um contador de revisão `rev`.
- O encaixe salvo guarda a revisão de cada peça utilizada.
- Ao abrir um encaixe cuja revisão não corresponda, avisar: “Peças alteradas desde o encaixe — reencaixar”.
- Bloquear exportação de corte até reencaixar, para impedir fabricação com geometria antiga.
- Preservar o mecanismo de conflito de gravação atual: se duas sessões editarem o mesmo produto, a segunda gravação deve receber conflito e recarregar em vez de sobrescrever silenciosamente.
- Confirmar como as revisões atuais são implementadas antes de adicionar campos.

## 10. Segurança, validação e integridade

Validar no servidor e no cliente, sem confiar no navegador:

- Payload de `sketch` limitado inicialmente a 2 MB.
- Números finitos e dentro de limites.
- IDs únicos e referências válidas.
- Limites de entidades, recursos, profundidade e tamanho de strings.
- Fórmulas com limite de tamanho, profundidade e tempo de execução.
- Ciclos de dependência.
- Ausência de HTML executável oriundo dos dados do esboço.
- Usar `textContent` ou mecanismos equivalentes de escape para textos dinâmicos.
- Não inserir HTML de nomes, variáveis ou expressões sem escape.
- Não usar `eval`, `Function` ou execução dinâmica insegura.
- Tratamento consistente de erros e rollback para a última solução válida.

## 11. Fases de implementação

Cada fase deve produzir algo utilizável, executar testes e preservar as fases anteriores.

### Fase 1 — Editor de forma livre

**Inclui:** abertura pelo card, viewport SVG, zoom/pan, seleção, mover, girar, espelhar, escalar, edição de nós, snap em nó/meio/grade, barra de propriedades, undo/redo e salvamento pelo fluxo existente.

**Aceite:**
- editar e salvar uma peça importada;
- o encaixe usa a geometria atualizada após reencaixar;
- desfazer/refazer pelo menos 50 operações;
- área e `sig` correspondem às funções de cálculo existentes;
- regressões existentes passam.

### Fase 2 — Esboço paramétrico

**Inclui:** ferramentas linha/arco/círculo/retângulo/rasgo, solver Rust/WASM selecionado, restrições, cotas dirigidas, estados de cor, arrasto elástico e inferências automáticas.

**Aceite:**
- desenhar a lateral da Poltrona Lótus e defini-la totalmente;
- alterar uma cota preservando as restrições;
- mostrar conflito e destacar a restrição culpada quando identificável;
- testar retas, arcos, tangência, graus de liberdade e desempenho.

### Fase 3 — Variáveis, fórmulas e conversão

**Inclui:** tabela `params`, fórmulas com funções matemáticas seguras, propagação para todas as peças, conversão de peças antigas e campo `src` em novas importações.

Funções a avaliar: `min`, `max`, `round`, `floor`, `ceil`, `sqrt` e `abs`.

**Aceite:**
- alterar `L` de 600 para 700 atualiza todas as quatro peças de exemplo;
- ciclos e variáveis desconhecidas são recusados com mensagens;
- DXF com linha e arco é convertido sem desvio além da tolerância definida.

### Fase 4 — Recursos de marcenaria e variantes

**Inclui:** furação em linha/circular, arredondamento, chanfro, offset, padrões, espelho, rebaixo, furo cego, tabela de variantes, geração e atualização de produtos.

**Aceite:**
- criar Poltrona Lótus P e G com peças recalculadas;
- lote com P (4) e G (2) encaixa como produtos comuns;
- alteração do produto-base permite atualizar variantes;
- Planejamento, encaixe e relatório continuam compatíveis.

### Fase 5 — Acabamento

- Guias e réguas.
- Cotas de referência.
- Copiar/colar entre peças.
- Biblioteca de peças-modelo.
- Exportação opcional “DXF de desenho”, separada dos arquivos de corte, com arcos reais, cotas na camada `COTAS` e restrições quando tecnicamente suportadas.

**Regra inviolável:** arquivos de corte nunca levam cotas, guias ou símbolos de restrição. EPS, DXF, DWG e SVG destinados ao corte devem conter somente a geometria de fabricação esperada pelo fluxo atual.

## 12. Testes obrigatórios

### Rust / núcleo paramétrico

- Precedência de expressões, funções, ciclos, variáveis desconhecidas, divisão por zero e limites.
- Adaptador de ida e volta sem perda de IDs.
- Tessellation com erro de corda ≤ 0,05 mm.
- Área de círculo dentro da tolerância definida em relação a πr².
- Reconhecimento de reta/arco com centro e raio dentro de ±0,05 mm quando a geometria original é conhecida.
- Casos de esboço totalmente definido, subdefinido, redundante e conflitante.
- Regressões e benchmarks do solver escolhido.

### JavaScript / e2e

- Abrir editor, alterar cota e salvar.
- Conferir `rings`, área e `sig`.
- Alterar variável e confirmar atualização das peças dependentes.
- Desfazer/refazer sem corromper o estado.
- Resolver conflito de revisão.
- Confirmar que os atalhos não interferem em campos de texto.

### Python / servidor

- Validar `sketch` e `params`.
- Recusar números não finitos, payload acima do limite, IDs repetidos, referências inválidas e aninhamento profundo.
- Testar dados legados sem `sketch`.
- Testar gravação concorrente e backups.

### WebAssembly

- Compilar para o alvo escolhido.
- Carregar localmente no navegador sem CDN.
- Resolver esboço e validar saída.
- Confirmar mensagens de erro úteis e ausência de travamento da interface.

### Regressão

Executar os 82 testes existentes, e2e e `test_dwg.py` (confirmar quantidade e nomes reais no repositório). Nenhuma fase é concluída com regressão não explicada.

## 13. Riscos e tratamentos

| Risco | Tratamento |
|---|---|
| Solver não converge ou salta para solução estranha | Chute inicial pela solução atual, limite de iterações, rollback e mensagem |
| Arrasto lento | Resolver por grupos/dependências, medir e otimizar com peças reais |
| Reconhecimento de arco incorreto | Mostrar desvio e manter geometria original até aceite |
| API de terceiros muda | Fixar commit e isolar integração no adaptador |
| Licença incompatível | Auditar licença e dependências antes de incorporar |
| Encaixe antigo | Revisão por peça e bloqueio de exportação até reencaixe |
| Variante desatualizada | `baseRev`, comparação de alterações e atualização controlada |
| Fórmulas maliciosas | Avaliação segura, limites e validação no servidor |
| Edição simultânea | Controle de revisão e conflito explícito |
| Instalador cresce | Manter módulo fora do instalador |

## 14. Arquivos previstos

Confirmar a estrutura real antes de criar ou modificar arquivos.

| Arquivo | Responsabilidade |
|---|---|
| `editor/editor.js` | Interface, viewport, ferramentas, painéis e histórico |
| `editor/sketch.js` | Modelo JS, tessellation e recursos 2D |
| `editor/esboco.wasm` + `editor/esboco.js` | Artefatos gerados por `wasm-bindgen` |
| `esboco/` | Crate Rust, adaptador do solver, expressões, graus de liberdade e reconhecimento geométrico |
| `esboco/THIRD-PARTY.md` | Licenças e avisos de terceiros |
| `server.py` / `store.py` | Validação e disponibilização condicional do módulo |
| `app.js` | Entrada do editor, parâmetros, variantes e revisão |
| `tests/test_sketch.py` | Validação de dados no servidor |
| `tests/sketch_check.js` | Testes de modelo e integração |
| `esboco/tests/` | Testes Rust do solver e adaptador |
| `docs/EDITOR_SOLVER_DECISION.md` | Decisão técnica CADCraft/SolidCraft |
| `README.md` | Instruções para compilar e ativar o módulo opcional |
| `installer/build.ps1` | Garantir exclusão de `editor/` e `esboco/` |

## 15. Pré-requisitos e build

Antes da Fase 2, verificar a instalação real de Rust, versão compatível com a edição utilizada pelo projeto, alvo `wasm32-unknown-unknown`, `wasm-bindgen-cli` e demais ferramentas exigidas pelo solver escolhido. Não presumir que `rustc` está no PATH.

Documentar comandos reproduzíveis para desenvolver, testar e compilar o módulo. Se a compilação WASM falhar, registrar o erro real e corrigir o ambiente ou a incompatibilidade antes de avançar.

## 16. Processo de trabalho obrigatório para Claude Code

1. Ler instruções do repositório, regras do projeto e estrutura real.
2. Verificar estado do Git e preservar alterações preexistentes do usuário.
3. Auditar `app.js`, `server.py`, `store.py`, importação DXF, `makeParts()`, `addParts()`, encaixe, exportação, módulos opcionais, instalador e testes.
4. Inspecionar SolidCraft e CADCraft, código, commits, licenças e dependências.
5. Produzir a matriz de capacidades e a decisão técnica documentada.
6. Construir prova de conceito mínima para solver, cotas, restrições, graus de liberdade e WASM.
7. Implementar uma fase de cada vez.
8. Executar testes unitários, integração, e2e e regressão após cada fase.
9. Revisar diffs e confirmar que o instalador continua excluindo o módulo.
10. Atualizar documentação com comandos, limitações e evidências.

Ao concluir cada fase, relatar arquivos criados/alterados, funcionalidades realmente implementadas, testes e resultados, limitações, regressões e próxima etapa. Não afirmar que um recurso funciona se for apenas visual, mockado ou não estiver conectado ao solver.

## 17. Critério final de aceitação

O módulo estará pronto quando o usuário puder abrir uma peça existente, editar geometria 2D, aplicar restrições reais, definir um esboço por cotas, criar variáveis e equações, modificar medidas sem perder relações geométricas, atualizar peças dependentes, gerar produtos variantes independentes e salvar contornos válidos para o encaixe — tudo sem quebrar os dados, relatórios, arquivos de corte, CNC ou testes existentes.

**Prioridade:** correção paramétrica, estabilidade matemática, precisão de fabricação, segurança e compatibilidade. A semelhança visual com SolidWorks/CorelDRAW é importante, mas não substitui a equivalência funcional.

**Nota de escopo:** esta especificação descreve o comportamento desejado. A implementação de cada recurso deve ser confirmada no código e validada por testes; não se presume que SolidCraft ou CADCraft forneçam, isoladamente, todos os recursos necessários.
