# Contrato do módulo Inventário (fonte de verdade entre servidor e tela)

Cadastro de aparelhos e máquinas. Rotas em `/api/local/inventario/<rest>`, estáticos em `/local/inventario/<arquivo>`
(só os do `STATIC`). Liga só com `NEST_LOCAL=1`. Não vai em instalador.

## Arquivos
| Arquivo | Papel |
|---|---|
| `api.py` | rotas, permissão, gravação de `data/inventario.json` |
| `inventario_calc.py` | validação dos campos e do próximo código (sem disco) |
| `inventario_anexos.py` | fotos e documentos em `data/inventario-anexos/` (o `backup.py` leva a pasta) |
| `inventario.js`, `inventario.css` | tela |
| `inventario_qr.js` | QR code da etiqueta (versão 2, correção M) |

## Vista (resposta do GET e de todo POST)
`{rev, locais: [{id, nome, _rv}], itens: [item], categorias: [str], proximo: "PM-0001", pode_apagar: bool}`.
O POST que mexe em um item devolve também `id`.

`item`: `{id, cod, nome, cat, marca, modelo, serie, desc, local, pos, resp, sit, cond, data, valor, forn, nf, gar,
fotos: [{id, nome, tipo, bytes}], docs: [idem], hist: [{t, texto, detalhe, por}], _rv}`. `cond` diz se foi comprado
novo ou usado; `valor` em centavos (inteiro ou `null`); datas em `AAAA-MM-DD`; `t` em segundos; `sit` é `uso`,
`parado`, `manut` ou `baixado` (esta só pela rota `baixa`).

## Rotas
| Rota | Corpo | Quem |
|---|---|---|
| `GET ""` | | quem tem o módulo |
| `GET anexo/<aid>` | | quem tem o módulo |
| `POST salvar` | `{item}` novo, ou `{rev, item}` com `id` | quem tem o módulo |
| `POST mover` | `{rev, id, local, pos, resp, motivo}` | quem tem o módulo |
| `POST manutencao` | `{rev, id, em, motivo}` | quem tem o módulo |
| `POST local/salvar` | `{local: {nome}}`, ou `{rev, local: {id, nome}}` | quem tem o módulo |
| `POST anexo/enviar` | `{id, classe, nome, dados}` (base64) | quem tem o módulo |
| `POST baixa`, `reativar`, `excluir` | `{rev, id}` (`baixa` leva `motivo`) | principal ou admin |
| `POST anexo/apagar` | `{rev, id, aid}` | principal ou admin |
| `POST local/apagar` | `{rev, id}`, só local sem item | principal ou admin |

`rev` no corpo é a revisão que a tela viu; se o registro mudou depois dela, 409. Arquivo ilegível, 503 e nada é gravado.

## Limites
3000 itens, 100 locais, 200 linhas de histórico, 5 fotos e 5 documentos por item; foto até 5 MB (jpg ou png),
documento até 10 MB (pdf, jpg ou png), 150 MB no total.
