# Contrato do módulo Editor de Peças

Referências obrigatórias: `docs/PLANO-EDITOR-PECAS.md` (plano localizado) e
`docs/mockup/editor-pecas-parametrico.html` (mockup visual e de comportamento — **toda**
funcionalidade dele deve funcionar de verdade, de forma genérica, não só no exemplo
"Lateral · Poltrona Lótus"). O mockup é demonstração com geometria fixa (`EF`, `ROLES`,
`geo()`); a implementação real usa entidades genéricas e solver de verdade.

Este arquivo é a fronteira entre as frentes. Mudou algo aqui? Avise o líder; ninguém muda
contrato sozinho.

## 1. Donos de arquivo (ninguém edita arquivo de outra frente)

| Frente | Arquivos |
|---|---|
| solver | `esboco/**`, `editor/esboco.js`, `editor/esboco_bg.wasm`, `docs/EDITOR_SOLVER_DECISION.md` |
| geometria | `editor/sketch.js`, `tests/sketch_check.js` |
| interface | `editor/editor.js`, `editor/editor.css`, `tests/editor_ui_check.js` |
| integração | `server.py`, `store.py`, `app.js`, `index.html`, `tests/test_sketch.py`, `tests/editor_e2e.js`, `README.md` |

Ninguém faz commit, troca de branch ou mexe em `installer/`, `motor/`, `engine.py`, `eps.py`.

## 2. Unidades e limites

- mm e graus em tudo que é gravado. Radianos só como exibição opcional (seletor do mockup).
- Comprimentos de cota em (0, 20000] mm; quantidades inteiras em [1, 500].
- Expressão: até 240 caracteres, aninhamento até 60, sem `eval`/`Function`.
- Limites de esboço: 2000 entidades, 4000 restrições, 1000 cotas, 200 recursos, 200 parâmetros,
  nomes até 60 caracteres, `sketch` serializado até 2 MB.

- Nomes (cota, recurso, `names`, parâmetro, variante): sem `"`, `@`, `;`. Parâmetros não podem ser reservados
  (`__proto__`, `constructor`, `prototype`, `pi`, `min max round floor ceil abs sqrt sin cos tan int sgn iif`), sem diferenciar maiúsculas.
- Cota `angle`/`arcangle` literal em (0, 360]; cota com `driven` falso exige `expr`. IDs únicos em ents ∪ groups ∪ feats.

## 3. Formato gravado

### Produto (`data/product_<id>.json`) — campos novos, opcionais

```json
{
  "params": [{"name": "L", "expr": "600", "desc": "largura"},
             {"name": "nFuros", "expr": "floor((L - 74) / 32) + 1", "desc": "furação 32"}],
  "variants": [{"id": "P", "name": "Poltrona Lótus P", "set": {"L": "520", "P": "420"}, "product": "<id gerado>"}],
  "origin": {"base": "<id do produto-base>", "variant": "P", "baseRev": 12}
}
```

`params` é lista (ordem importa na "Vista ordenada"). Nome: `^[A-Za-z_][A-Za-z0-9_]*$`, único sem diferenciar maiúsculas.

### Peça (`parts[]`) — campos existentes intactos; novos opcionais

- `sketch` (abaixo), `geo` (hash hex de `rings`+`pk`, recalculado ao salvar pelo editor), `src` (entidades DXF de origem, Fase 3).

```json
"sketch": {
  "v": 1,
  "name": "Esboço1",
  "ents": [
    {"id": "p1", "t": "pt", "x": 0, "y": 0},
    {"id": "p2", "t": "pt", "x": 600, "y": 0},
    {"id": "l1", "t": "line", "a": "p1", "b": "p2"},
    {"id": "a1", "t": "arc", "c": "p5", "a": "p3", "b": "p4"},
    {"id": "c1", "t": "circle", "c": "p6", "r": 20},
    {"id": "l9", "t": "line", "a": "p7", "b": "p8", "aux": true}
  ],
  "cons": [{"id": "k1", "t": "horizontal", "e": ["l1"]}, {"id": "k2", "t": "fix", "e": ["p1"]}],
  "dims": [{"id": "d1", "name": "D1", "t": "hdist", "e": ["p1", "p2"], "expr": "L", "driven": false, "at": [300, -66]}],
  "feats": [{"id": "f1", "name": "Furação em linha1", "t": "holeRow", "on": true,
             "p": {"n": "nFuros", "pitch": "32", "x": "37", "y": "37", "d": "5", "depth": "12"}, "ref": ["l1"]}],
  "groups": [{"id": "g1", "t": "slot", "e": ["l3", "l4", "a2", "a3"]}]
}
```

- Arco: centro `c`, início `a`, fim `b`, sempre anti-horário de `a` para `b` (Y para cima).
- `aux: true` = geometria de construção (não vira contorno).
- Tipos de restrição `t`: `coincident`, `horizontal`, `vertical`, `parallel`, `perpendicular`,
  `tangent`, `concentric`, `equal`, `symmetric` (e: [p, q, linha]), `midpoint` (e: [pt, linha]),
  `collinear`, `pointOn` (e: [pt, ent]), `fix`.
- Tipos de cota `t`: `dist` (alinhada), `hdist`, `vdist`, `len` (linha), `radius`, `diameter`,
  `angle` (e: [linha, linha]), `arclen`, `arcangle`, `slotlen`. `driven: true` = cota de referência (só mede).
- Nome completo de cota para equações: `"D1@Esboço1"`; de recurso: `"D2@Furação em linha1"`.
  Expressões referenciam parâmetros pelo nome (`L`) e cotas pelo nome completo entre aspas.
- Tipos de recurso `t`: `hole`, `holeRow`, `holeCirc`, `slot` (rasgo oblongo), `pocket` (rebaixo),
  `blind` (furo cego), `fillet`, `chamfer`, `offset`, `lpattern`, `cpattern`, `mirror`.
  Parâmetros em `p` são **expressões** (string). `on: false` = suprimido.
- `guides` opcional no sketch: `[{id, o:"h"|"v", at:mm}]` (até 200; só edição, nunca vai para contorno nem arquivo de corte).
  `names` opcional: `{param: "D1"}` nome de cota de cada parâmetro (renomeável, único dentro do recurso; padrão D1, D2… na ordem).
- `pocket`/`blind` geram `pk[]` no formato atual de `makeParts`: `{r: ring, d: profundidade, k: 'rebaixo'|'furo'}`.

### `src` — entidades DXF de origem (Fase 3, escrito pela frente integração)

Gravado por `parseDXF`/`makeParts` em importações novas de DXF/DWG (peças antigas e SVG não têm). Lista compacta de
arrays, em **mm** e no **mesmo referencial de `rings`** (já transladado para a origem 0,0 da peça), números com até 4 casas:

```json
"src": [
  ["L", x1, y1, x2, y2],
  ["A", cx, cy, r, a0, a1],          // graus, anti-horário de a0 para a1 (como o DXF)
  ["C", cx, cy, r],
  ["P", 1, [x, y, bulge, x, y, bulge, ...]],   // LWPOLYLINE/POLYLINE: 1 = fechada; bulge do vértice para o seguinte
  ["L", 0, 0, 10, 0, "REBAIXO_5"]    // camada opcional no fim, só quando não é "0"
]
```

- SPLINE e ELLIPSE viram `P` com bulge 0 (pontos já calculados). TEXT, DIMENSION, HATCH, INSERT não entram.
- Cada entidade vai para a peça cuja caixa externa (a menor, se houver várias) contém a caixa dela, com folga de 0,5 mm.
- Limites (servidor): até 20000 entidades por peça, 2 MB serializado, números finitos em ±1e6, raio > 0, `P` com ≥ 2 vértices.
- Só o produto guarda `src`; o encaixe (projeto) e os arquivos de corte nunca levam.

## 4. API do solver (`editor/esboco.js`, ES module gerado por `wasm-bindgen --target web`)

```js
import init, * as E from './esboco.js';   // await init() uma vez
E.evaluate(json)   // json: {params:[...], dims:[{key,name,expr,driven,unit}], ang:'deg'|'rad', meas:{key:valor}}
                   // -> {params:{nome:{v}|{err}}, dims:{key:{v}|{err}}, order:[nomes em ordem de dependência]}
                   //    erros: ciclo, nome desconhecido, divisão por zero, domínio, não finito, fora do intervalo
E.check_expr(expr) // -> {ok:true, ids:[...]} | {ok:false, err:"..."}  (sintaxe + nomes usados)
E.solve(json)      // json: {sketch, values:{dimId:mm|graus}, drag?:{id, x, y}}
                   // -> {ok, ents:[{id,x,y}|{id,r}], state:'under'|'full'|'over', dof:n,
                   //     free:[entIds com GL], conflict:{cons:[ids], dims:[ids]}, redundant:{cons:[],dims:[]}, err?}
                   //    falha -> ok:false e ents ausente (o chamador mantém a última solução válida)
E.dof(json)        // igual a solve sem mover nada; para "Definir totalmente" e cores
E.autodim(json)    // -> {cons:[...], dims:[...]} sugeridos para deixar totalmente definido
E.recognize(json)  // json: {rings, tol:0.05, angTol:1} -> {sketch, maxDev} (retas+arcos, restrições evidentes)
```

Funções do avaliador: `min max round floor ceil abs sqrt sin cos tan int sgn iif`, operadores
`+ - * / ^ ( ) < > <= >= = <>`, separador de argumentos `;` (e `,` dentro de função), decimal com `.` ou `,`, constante `pi`.
Mesma semântica do `evaluate()` do mockup.

Adendo (entregue pela frente solver, vale como contrato): `solve`/`dof` devolvem também `meas:{dimId: valor}` (usar para cotas
`driven`); todas aceitam objeto ou string JSON; JSON inválido → `ok:false`. `dof` não move nada. `drag.id` de linha/arco/círculo
translada a entidade (alvo = meio da linha ou centro). Cota com `unit:"deg"` aceita (0, 360]. `unit:"pos"` = coordenada/posição: qualquer finito em [-20000, 20000]; `unit:"off"` = deslocamento com sinal, mesmo intervalo, ≠ 0. `slotlen` = distância entre centros + r1 + r2.
Build com `--no-typescript`.

Arrasto: `drag` desloca a entidade para o mais perto possível do alvo respeitando restrições,
partindo da solução atual. Meta: < 8 ms por quadro com 200 entidades.

## 5. API de geometria (`editor/sketch.js`, ES module, funções puras, sem DOM)

```js
export const TOL = 0.05;
export function newSketch(name)                       // esboço vazio
export function fromRings(rings, pk)                  // peça antiga -> esboço livre (linhas, sem cotas)
export function tessellate(sketch, solved)            // -> {rings:[[x,y]...], pk:[...]} contorno externo primeiro; arcos com erro de corda <= 0,05 mm
export function applyFeatures(sketch, solved, vals)   // recursos -> geometria adicional (furos, padrões, rebaixos...)
export function checkContour(rings)                   // -> {ok, errs:[{msg, at:[x,y]}]} fechado, sem autointerseção, furos internos
export function props(rings, pk)                      // -> {A, w, h, perim, holes, cx, cy}
export function measure(a, b)                         // distância/ângulo entre entidades
export function ops                                    // {trim, extend, offset, fillet, chamfer, mirror, lpattern, cpattern,
                                                      //  move, copy, rotate, scale, stretch, convert, split, insertNode, deleteNode, lineToArc, arcToLine}
                                                      // cada op: (sketch, args) -> {sketch novo, err?}; nunca muta a entrada
export function snapCandidates(sketch, solved, p, opts) // nó, meio, centro, interseção, tangente, grade
export function infer(sketch, solved, p0, p1)         // relações inferidas ao desenhar (horizontal, vertical, coincidente, paralela, tangente)
export function geoHash(rings, pk)                    // hash estável para detectar mudança de geometria
```

Adendo (entregue pela frente geometria, vale como contrato):
- `tessellate` devolve também `open` e `errs`. `applyFeatures` devolve o resultado completo
  `{rings, pk, errs:[{id,msg}], ok, open}`. `vals[featId][param]` = número, mais `vals.th` opcional.
- Chaves de `p` por recurso: documentadas no topo do bloco de recursos em `editor/sketch.js`
  (`slot {x,y,len,w,ang?}`, `holeCirc {n,R,d,a0?,ang?,cx,cy|ref}`; `mirror` usa `ref[0]` como eixo; padrões usam `ref` = ids de recursos).
- `ops.draw(sketch, {kind (ou shape), pts...})` para todos os comandos de desenho: point, line, cline, rect, rectc, rect3, para, circle,
  circle3, arc, arc3, arct, slot, slotc, slotarc. Toda op devolve `{sketch, created, dropped:{cons,dims,feats}}` ou `{sketch, err}`.
- `ops.convert`: `{rings}` importa contornos; `{ids, aux}` alterna geometria de construção. `insertNode` = `split`.
- `props` inclui `pockets`. `measure(a, b)` aceita entidades de `shape(sketch, solved, id)` ou pontos `[x,y]`; uma só = comprimento/raio.
- Extras exportados: `shape`, `ringArea`.
- `ops.draw`: `arct` com `tan` = linha **ou arco** de partida (tangente no ponto, sentido anti-horário gravado; devolve `tangent`); `linemid` = `pts:[meio, ponta]` (devolve `midpoint` com o ponto do meio).
- Aparar: `ops.trim(sketch, {id, at})` = até o mais próximo (remove o trecho clicado entre as interseções vizinhas); `ops.smartTrim(sketch, {path:[[x,y]...]})` = inteligente (cada trecho que o traço cruza sai; entidade sem interseção some inteira). Ambos devolvem `created`/`dropped`.
- `drawingDXF(sketch, solved, {dims:[{id,name,t,e,at,txt}], rels?, vals?, h?})` -> string DXF R12 (AC1009, mm, `$INSUNITS 4`) só para desenho: CONTORNO (LINE/ARC/CIRCLE), RECURSOS, `REBAIXO_<prof>`/`FURO_<prof>` no ENTITIES; COTAS, CONSTRUCAO, RESTRICOES no bloco `ANOTACAO` + INSERT (o `parseDXF` lê só a geometria). Nunca usado nos arquivos de corte.
- `ops.fitArc(sketch, {ids, tol=0,1})`: cadeia aberta de linhas vira um arco pelas mesmas pontas (centro por mínimos quadrados na mediatriz da corda); exige ≥ 3 segmentos; recusa se o desvio dos nós passar de `tol`, se virar > 25° entre segmentos ou para lados diferentes, se não for cadeia contínua ou se for fechada. Vizinha única que já faz ≤ 1° com o arco ganha `tangent`. `created = [arco, centro]`.
- `ops.reduceNodes(sketch, {ids?, tol=0,1})`: Douglas-Peucker nas cadeias de linhas (`ids`, ou todas as linhas que não são construção); fica todo nó de ponta, com 3+ entidades, canto > 20° ou com restrição/cota/recurso. Quantos nós saíram = diferença de pontos.
- `chainOf(sketch, solved, id, {tangent?, ang=20})` -> ids ligados pelas pontas ("Selecionar cadeia"). `tangent`: só nós com 2 entidades e mudança ≤ `ang`; entre linhas, não entra numa linha > 4× a maior já na cadeia (o arredondado tessellado não escorre para as retas tangentes).
- `ops.offset` e o recurso `offset` recusam (erro "grande demais" / "faz … desaparecer") quando uma entidade some ou se inverte, quando o resultado se cruza, ou quando um anel inverte o sentido. Cantos côncavos usam sempre a interseção (esquadria); só o lado convexo é chanfrado.

## 6. API pública do editor (`editor/editor.js`, ES module)

Ao carregar, define `window.PartEditor`:

```js
PartEditor.open({
  product,          // doc do produto (somente leitura; o editor trabalha numa cópia)
  partId,
  calc: {makeParts, partSig},   // funções do app.js — o editor NÃO recalcula área/sig por conta própria
  onSave: async ({part, params, variants, rebuilt}) => {}, // rebuilt opcional: [{id, rings,w,h,A,holes,pk,geo}] outras peças do produto
                                              // reconstruídas com os params novos ("Aplicar a todas as peças"); o app troca só esses campos
  nestInfo: [{plan, name, at}],               // encaixes/planejamentos que usam este produto (aviso "Saída para o encaixe"); [] se nenhum
  onClose: () => {},
  onGenerateVariants: async (variants) => {}, // [{id,name,set}] — app.js cria os produtos
  library: {                                  // biblioteca de peças-modelo (Fase 5), gravada pelo app.js
    list: async () => [{id, name, part}],     //   part no formato de parts[] (rings, w, h, A, holes, pk?, sketch?, geo?, src?)
    add: async ({name, part}) => ({id, name}),//   nome até 120; o app tira id/qty/giro/material da peça; erro = exceção com mensagem
    remove: async (id) => true|false,         //   tira da biblioteca (o arquivo fica marcado como excluído em data/)
  },
  onExport: ({name, text, type}) => nomeBaixado, // "DXF de desenho" (drawingDXF de sketch.js): o app baixa com dl().
                                              //   extensões aceitas dxf/svg/txt/json; sem extensão usa type (padrão .dxf); até 50 MB.
                                              //   Separado do corte: nunca passa pelos arquivos de corte do encaixe.
})
PartEditor.rebuildPart(product, part, set)  // recalcula uma peça com outro conjunto de valores (variantes) -> part | {err}
PartEditor.close()
```

Montagem: `index.html` já tem `<div id="partEditor" hidden>` em tela cheia (z-index 35). `open()` monta a UI dentro dele
e tira `hidden`; `close()` esvazia, põe `hidden` e chama `onClose`. `onSave` troca só `rings/w/h/A/holes/pk/sketch/geo/src`
(nome, qtd, giro, material ficam com o app; `sig` o app recalcula).

Regras: o editor nunca chama `/api/*` diretamente; quem grava é o `app.js`. Textos dinâmicos via
`textContent` ou `esc()`. Atalhos só quando o foco não está em INPUT/SELECT/TEXTAREA/contentEditable.

## 7. Integração (app.js / server.py / store.py)

- `server.py`: `editor_available()` = `(ROOT/"editor"/"editor.js").is_file()`; `/api/modules` ganha `"editor"`;
  `_static` serve **somente** `/editor/editor.js`, `/editor/editor.css`, `/editor/sketch.js`, `/editor/esboco.js`
  (`text/javascript`), `/editor/esboco_bg.wasm` (`application/wasm`) quando disponível.
  CSP: acrescentar `'wasm-unsafe-eval'` a `script-src` (nunca `'unsafe-eval'`).
- `store.py`: `validate_sketch()` e `validate_params()` em `save_project` para `kind == "product"`, com os limites do §2.
- `app.js`: `prodPayload` (`app.js:1895`) passa a levar `params`, `variants`, `origin`; extrair `partSig(p)`
  da fórmula de `addParts` (`app.js:95`); botão "Editar peça" no card (`app.js:1932`) quando `m.editor`;
  `loadModules` carrega `/editor/editor.js` com `type="module"` e `/editor/editor.css`;
  `sendPlan` grava `prodRev` e `geo` na peça copiada; aviso "Peças alteradas desde o encaixe — reencaixar".
- Variantes: `onGenerateVariants` cria um produto por variante com `PartEditor.rebuildPart`, grava `origin`;
  "Atualizar variantes" compara `baseRev` e pede confirmação antes de sobrescrever.
- Biblioteca de peças-modelo: `data/part_<id>.json` = `{name, part}` (servidor confere nome, contorno e sketch/geo/src;
  descarta o resto), índice `{id, name, createdAt}` na chave `library` do `store.json`; rotas `GET/POST /api/part/<id>` e
  `POST /api/part/<id>/delete` (renomeia, não apaga). `models` do store.json **não** foi reaproveitado: já são os modelos de cor das peças.

## 8. Verificação

- Python: `py -3 -m unittest discover -s tests`
- Node: `node tests/e2e_jsdom.js`, `node tests/sim_check.js`, `node tests/qr_check.js`, `node tests/sketch_check.js`, `node tests/editor_ui_check.js`
- Rust: `cargo test` em `esboco/`; build: `cargo build --release --target wasm32-unknown-unknown` + `wasm-bindgen --target web --out-dir ../editor`
- Navegador: preview `nesting-teste` (`.claude/launch.json`, dados em pasta temporária — nunca nos dados reais).

## 9. Adendo 23/10/2026 — spline, padrão linear, espelho, reduzir nós, configurações

Vale como contrato para todas as frentes. Tudo é opcional e compatível: esboço gravado antes continua abrindo igual.

### 9.1 Spline (curva livre)
- Entidade: `{"id":"s1","t":"spline","p":["p1","p2",...],"closed":false}`. `p` = 2 a 500 ids de `pt` existentes, sem repetir
  id; `closed: true` exige 3+ pontos. `aux` vale como nas outras entidades.
- Curva **Catmull-Rom centrípeta** (alfa 0,5) que passa por todos os pontos na ordem de `p`. Aberta: pontas fantasmas por
  reflexão (`P-1 = 2·P0 − P1`, idem no fim). Fechada: o último ponto liga no primeiro, contínua.
- Pontas da cadeia (encadear contorno, `chainOf`, snaps de ponta): `p[0]` e `p[último]` (aberta). Snaps: nós da spline = `end`.
- Solver: entra como `Ent::Spline` (tabela lateral de índices). Não acrescenta variáveis: GL = GL dos seus pontos. `drag.id`
  de spline translada todos os pontos (alvo = média dos nós; a interface usa a mesma referência). Restrição ou cota que cite a spline (não os pontos dela) → erro
  `“<tipo>” não se aplica a spline`. Restrições e cotas nos **pontos** funcionam normalmente (`coincident`, `fix`, `dist`, `hdist`...).
- `tessellate`: erro de corda ≤ `TOL` (0,05 mm) por subdivisão adaptativa. Arquivo de corte recebe o anel tesselado.
- `drawingDXF`: **R12 não tem SPLINE** → `POLYLINE` tesselada na camada `CONTORNO` (ou `CONSTRUCAO` se `aux`).
- `shape(sketch, solved, id)` de spline: `{t:'spline', pts:[[x,y]...] (tesselado), ctrl:[[x,y]...], closed}`; `measure` = comprimento.
- Ops que aceitam spline: `draw {kind:'spline', pts:[[x,y]...], closed?}`, `move`, `copy`, `rotate`, `scale`, `stretch`, `mirror`,
  `lpattern`, `cpattern`, `convert` (aux), `insertNode {id: splineId, at:[x,y]}` (põe um ponto no trecho mais perto),
  `deleteNode` (mínimo 2 pontos; 3 se fechada), apagar. Nova `ops.splineToLines(sketch, {id, tol=TOL})` → linhas encadeadas
  (para quem precisar aparar). `trim`, `extend`, `offset`, `fillet`, `chamfer`, `fitArc`, `reduceNodes` sobre spline → `err`
  `Converta a spline em linhas antes (Ferramentas › Spline em linhas)`. shortcut: tangência/aparar em spline ficam para depois.
- `store.py`: valida o formato acima; qualquer outra chave da entidade é descartada.

### 9.2 Padrão linear (esboço `ops.lpattern` e recurso `lpattern`)
Argumentos do esboço (`ops.lpattern(sketch, a)`), todos opcionais exceto `ids`:
- `n1` (total na direção 1, com a semente; padrão `n`, depois 2), `d1` (mm), `ang1` (graus) **ou** `dir1` (id de linha: direção
  da linha de `a` para `b`), `rev1` (bool, inverte).
- `n2` (padrão 1), `d2`, `ang2` (padrão `ang1 + 90`) **ou** `dir2`, `rev2`.
- `mode: 'pitch'` (padrão: `d` = passo entre instâncias) | `'total'` (`d` = distância da semente à última; passo = d/(n−1)).
- `skip: [[i,j], ...]` instâncias puladas (i em 0..n1−1, j em 0..n2−1; `[0,0]` = semente, proibido).
- `seedOnly: true` = a direção 2 só repete a semente (instâncias `(0,j)`), não a linha inteira.
- `dim: true` = **cotar o passo**: cria linhas de construção ligando um ponto da semente ao ponto correspondente de cada instância
  ao longo de cada direção, com `equal` e `collinear` entre elas e uma cota `len` (nome automático `Dn`, `expr` = valor) na
  primeira linha de cada direção; devolve as cotas novas em `dims`. Mudar a cota (ou uma equação/variante que a dirija) move o padrão.
  Rigidez: cada ponto da cópia liga ao ponto de apoio da própria cópia por linha de construção com `equal` + `parallel` à linha
  equivalente da semente (`coincident` se coincide); círculos copiados ganham `equal`; colunas da grade seguem a de baixo; a 1ª linha
  de cada direção fica presa (`parallel` à `dir`, `horizontal`/`vertical` em eixo, `perpendicular` à direção 1 a 90°). Passou de
  2000 entidades → recusa.
- Compatível: `{n, dx, dy}` sem os novos = comportamento antigo (direção e passo = vetor `dx,dy`).
- Limites: `n1·n2 ≤ 500`; entidades finais ≤ 2000; passo 0 recusado.

Recurso `lpattern`: `p` ganha `n1 d1 ang1 n2 d2 ang2 total seed` (expressões; `total`/`seed` = 0 ou 1); `n/dx/dy` antigos
continuam valendo quando `n1` falta. Campos novos no recurso (fora de `p`): `skip: [[i,j]...]` (até 500 pares de inteiros 0..499)
e `dir: [idLinha|null, idLinha|null]` (direção por linha, sobrepõe `ang`). `store.py` valida e descarta o resto.

### 9.3 Espelho (esboço `ops.mirror` e recurso `mirror`)
- `ops.mirror(sketch, {ids, mode, axis?, at?, copy=true, rel=true})`:
  `mode: 'line'` (padrão; `axis` = id da linha), `'h'` (eixo horizontal por `at`), `'v'` (vertical por `at`), `'point'`
  (simetria central em `at`). `at` = `[x,y]` | `'origin'` (padrão) | `'center'` (centro da caixa das entidades não-construção do esboço).
- `h`/`v` com `rel: true` criam uma linha de construção como eixo (com `horizontal`/`vertical`) e usam `symmetric`, como no modo linha.
  Com `at:'origin'` o eixo ganha `pointOn [o0, eixo]` (ou `fix` numa ponta se o esboço não tem `o0`); pontos reaproveitados sobre o eixo
  ganham `pointOn` (menos as pontas do eixo e os já presos).
  `rel: false` = cópia solta, sem relação. `point` nunca cria relação. `copy: false` = substitui (move) o original.
- Recurso `mirror`: `p` ganha `am` (0 linha, 1 horizontal, 2 vertical, 3 ponto), `ax`, `ay` (expressões, mm). Com `am` = 0,
  `ref[0]` é a linha do eixo (como hoje); com `am` > 0, `ref` são só os recursos.
- **Espelho dinâmico** é só da interface: com ele ligado, cada `ops.draw` que cria entidades é seguido de `ops.mirror`
  (copy, rel) sobre o criado, na mesma ação de desfazer.

### 9.4 Reduzir nós (`ops.reduceNodes`)
- `ops.reduceNodes(sketch, {ids?, mode, tol})`. `mode: 'exact'` | `'max'`. Sem `mode`: `'max'` se vier `tol`, senão `'exact'`
  (compatível com as chamadas antigas).
- `exact`: remove só o que não muda a forma — pontos coincidentes (≤ 1e-6 mm) fundidos, segmentos de comprimento zero,
  nós colineares (desvio ≤ 1e-6 mm), arcos vizinhos concêntricos de mesmo raio e mesmo sentido fundidos num só.
  Mantém todas as proteções de hoje (pontas, grau 3+, restrição/cota/recurso).
- `max`: o Douglas-Peucker de hoje com `tol` (padrão 0,1) **e** troca por arco as cadeias de 3+ linhas cujos nós estão no mesmo
  círculo dentro de `tol` (mesma lógica de `fitArc`).
- **Conferência obrigatória**: depois de reduzir, mede o desvio de Hausdorff (nos dois sentidos) entre a geometria tesselada de
  antes e de depois de cada cadeia mexida. Passou do limite (1e-6 mm no `exact`, `tol` no `max`) → aquela cadeia volta como era.
- Devolve também `info: {before, after, dev}` (nós antes/depois no esboço todo e maior desvio medido, mm).

### 9.5 Configurações do editor (`localStorage` `pe-cfg`, só interface)
- JSON `{v:1, grid, nudge, step, snapOn, snap:{end,mid,center,inter,tan,grid,guide}, ang:'deg'|'rad', dark, rtol, ftol,
  rmode:'exact'|'max', repeat, dynMirror, keys:{<comando>: "<tecla>"}}`. Lido com `try/catch`; chave desconhecida, tipo errado
  ou número fora da faixa → padrão daquela chave. `pe-dark` antigo é migrado e removido.
- `keys`: tecla simples (letra, dígito, F1–F12) ou `Ctrl+<letra>`; sem duplicar; reservadas (recusadas): `Ctrl+W`, `Ctrl+T`,
  `Ctrl+N`, `Ctrl+R`, `Ctrl+L`, `Ctrl+P`, `Ctrl+Shift+*`, `F5`, `F11`, `F12`, Esc, Del, Backspace, Tab, Enter, espaço, setas.
  Importar JSON: até 64 KB, mesma validação; nada do arquivo vira HTML sem `esc()`.
- `repeat: true` = Enter/espaço com a ferramenta Selecionar e nada em andamento repete a última ferramenta de desenho/modificação.
