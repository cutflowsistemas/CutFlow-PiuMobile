# Contrato do módulo Inventário (fonte de verdade entre servidor e tela)

Cadastro de aparelhos e máquinas, itens de TI e computadores. Rotas em `/api/local/inventario/<rest>`, estáticos em
`/local/inventario/<arquivo>` (só os do `STATIC`). Liga só com `NEST_LOCAL=1`. Não vai em instalador.

## Arquivos
| Arquivo | Papel |
|---|---|
| `api.py` | rotas, permissão, peças, venda, gravação de `data/inventario.json` |
| `inventario_calc.py` | listas (status, tipos, posições), validação dos campos e próximo código (sem disco) |
| `inventario_anexos.py` | fotos e documentos em `data/inventario-anexos/` (o `backup.py` leva a pasta) |
| `inventario.js`, `inventario.css` | tela e etiquetas |
| `inventario_qr.js` | QR code da etiqueta (versão 2, correção M) |

## Vista (resposta do GET e de todo POST)
`{rev, locais: [{id, nome, _rv}], itens: [item], categorias, categorias_pc, tipos_ti: {tipo: {campos, rede}},
rotulos: {campo: rótulo}, slots: [{id, nome, tipo}], proximo: "PM-0001", proximos: {geral, ti, pc}, pode_apagar}`.
O POST que mexe em um item devolve também `id`.

`item`: `{id, cod, area, nome, cat, marca, modelo, serie, qtd, desc, local, pos, resp, sit, cond, data, valor, forn,
nf, gar, fotos: [{id, nome, tipo, bytes}], docs: [idem], hist: [{t, texto, detalhe, por}], _rv}`.
`cond` diz se foi comprado novo ou usado; `valor` em centavos (inteiro), total do cadastro; datas em `AAAA-MM-DD`;
`t` em segundos.

- `area`: `geral` (itens da fábrica, código `PM-`), `ti` (`TI-`) ou `pc` (`PC-`). Ausente (cadastro antigo) = `geral`.
  Não muda depois de criado.
- `qtd`: 1 a 9999; computador é sempre 1. Ausente = 1.
- `ti`: `cat` é o tipo; guarda `tela, conexao, tecnologia, portas, potencia, cap, comp, espec, imei, so, disco, host,
  ip, mac, programas, remoto`, preenchidos só os do tipo.
- `pc`: `cat` é Desktop, Notebook, Servidor ou All-in-one; campos `so, programas, host, ip, mac, remoto`. Não há
  campo de senha.
- Peça instalada: `pc` (id do computador) e `slot` (`cpu, placa, ram1, ram2, video, fonte, disco1, disco2`).
- `venda`: `{valor, comprador, data}`, quando `sit` é `venda` ou `vendido` (um item baixado pode guardar o anúncio
  até ser reativado).

## Status (`sit`)
`novo, uso, usado, aguarda, manut, parado, lixo` (escolhidos no cadastro); `venda`, `vendido` (rota `venda` ou
destino de uma peça); `baixado` (rota `baixa`). Sair de `vendido` é só do principal ou de um administrador.
`vendido` e `baixado` ficam fora dos totais.

## Rotas
| Rota | Corpo | Quem |
|---|---|---|
| `GET ""` | | quem tem o módulo |
| `GET anexo/<aid>` | | quem tem o módulo |
| `POST salvar` | `{item}` novo, ou `{rev, item}` com `id`. Computador novo pode levar `{rev, pecas: {slot: id}}`; peça nova, `{rev, instalar: {id, slot}}` | quem tem o módulo |
| `POST peca` | `{rev, id, slot, nova?, destino?, venda?, motivo?}` (`id` é o computador) | quem tem o módulo |
| `POST venda` | `{rev, id, venda: {valor, comprador, data, vendida}}` | quem tem o módulo (já vendido: principal ou admin) |
| `POST separar` | `{rev, id, qtd, sit, motivo?}`; devolve o `id` do cadastro novo | quem tem o módulo |
| `POST mover` | `{rev, id, local, pos, resp, motivo}` | quem tem o módulo |
| `POST manutencao` | `{rev, id, em, motivo}` | quem tem o módulo |
| `POST local/salvar` | `{local: {nome}}`, ou `{rev, local: {id, nome}}` | quem tem o módulo |
| `POST anexo/enviar` | `{id, classe, nome, dados}` (base64) | quem tem o módulo |
| `POST baixa`, `reativar`, `excluir` | `{rev, id}` (`baixa` leva `motivo`) | principal ou admin |
| `POST anexo/apagar` | `{rev, id, aid}` | principal ou admin |
| `POST local/apagar` | `{rev, id}`, só local sem item | principal ou admin |

`rev` no corpo é a revisão que a tela viu; se o registro mudou depois dela, 409. Arquivo ilegível, 503 e nada é gravado.

## Peças
- Entra só item `ti` do tipo da posição, solto e `novo` ou `usado`. De um lote sai uma unidade, com código próprio e o
  valor dividido (o resto dos centavos fica no lote).
- `peca` instala (`nova`), retira (`destino`) ou substitui (os dois) numa gravação só. `destino`: `estoque` (vira
  `usado`), `aguarda`, `lixo` ou `venda` (exige `venda`). A peça retirada vai para o Almoxarifado, se existir.
- Peça instalada segue o local e o usuário do computador e não se move, baixa, vende nem exclui sozinha.
- Computador com peças não pode ser baixado, excluído nem marcado como vendido.

## Lotes
`separar` tira `qtd` unidades (menos que o total) para um cadastro novo, com código da mesma área, `sit` entre os do
cadastro e o valor proporcional (o resto dos centavos fica no lote). Não vale para peça instalada, baixado ou vendido.
Fotos, documentos, histórico e anúncio de venda não vão junto.

## Busca na tela
Procura na aba aberta; se não houver nada nela, mostra em quais há. Enter com um código exato abre a ficha em qualquer
aba (é o que o leitor de etiquetas 2D faz).

## Etiquetas
Impressão pelo navegador com o driver da Argox, `@page` no tamanho escolhido, uma por página: 100×30, 60×30, 50×25,
40×25 mm ou outro (30 a 100 × 20 a 30). Quanto menor, menos linhas. O último tamanho fica no navegador.

### QR que abre o cadastro
O QR (versão 3, 29×29, até 42 bytes) leva `<endereço do programa>/#i=<código>`, ex.: `http://192.168.0.10:8080/#i=TI-0007`.
A câmera do celular abre o link; o módulo muda para o Inventário, carrega, abre a ficha na aba do cadastro e limpa o `#`.
Código que não existe: aviso "Cadastro … não encontrado". Sem sessão, o login devolve o `#i=` ao entrar (`login_page.py`).
- O endereço é um campo da janela de etiquetas (`http(s)://host[:porta]`, sem barra no fim), lembrado no navegador; a sugestão é
  o primeiro domínio de `NEST_HOSTS` (`local/hospedado.txt`, com https://) ou, sem ele, o primeiro IP da rede e a porta, vindos de
  `rede` na vista (`{on, porta, enderecos, dominio}`). Vazio = o QR
  leva só o código. Endereço inválido ou que não cabe nos 42 bytes trava a impressão.
- O celular só abre com "Acesso pela rede" ligado (a janela avisa quando está desligado) e o usuário entra com o login dele.
  Endereço da internet que muda (`*.trycloudflare.com`) invalida as etiquetas já impressas: use IP fixo ou domínio próprio.

## Limites
3000 itens, 100 locais, 200 linhas de histórico, 5 fotos e 5 documentos por item; foto até 5 MB (jpg ou png),
documento até 10 MB (pdf, jpg ou png), 150 MB no total.
