# Contrato do módulo Monitoramento (fonte de verdade entre backend e tela)

Painel sobre esta máquina e o CutFlow; só grava o próprio histórico e as regras de aviso. Rotas em `/api/local/monitoramento/<rest>`, estáticos em
`/local/monitoramento/<arquivo>` (só os do `STATIC`). Liga só com `NEST_LOCAL=1`. Exemplos de resposta em
[contrato.json](contrato.json): são exemplos para os testes, nunca valores usados pelo programa.

Entrega em fases (a coluna "Fase" diz quando cada parte entrou). Bloco sem fonte vem `null`, e o motivo vai em
`estado.indisponivel`.

## Arquivos
| Arquivo | Papel |
|---|---|
| `api.py` | rotas, permissão, `iniciar`/`parar` |
| `monitoramento_calc.py` | cálculos puros (taxas, saúde) |
| `monitoramento_coletor.py` | threads, buffer circular, montagem do estado |
| `monitoramento_gancho.py` | medidor: o que o servidor vê de cada pedido, resumido em memória |
| `monitoramento_dados.py` | registros em linhas JSON (com teto) e o arquivo das regras |
| `monitoramento_gravador.py` | batimentos, marcadores de partida e parada, registros por minuto e por hora |
| `monitoramento_avisos.py` | alertas e gargalos em funcionamento |
| `monitoramento_integridade.py` | tamanho e validade dos arquivos (só leitura) |
| `monitoramento_coleta.py` | base dos leitores e escolha por sistema |
| `monitoramento_coleta_win.py`, `monitoramento_coleta_linux.py` | leitura do sistema operacional |
| `monitoramento.js`, `monitoramento.css` | tela |

## Ligação com o núcleo (gancho)
O `server.py` chama `iniciar(nucleo)` quando o servidor sobe (e de novo se o módulo for recarregado) e
`parar(final)` quando ele sai (`final=False`) ou quando o servidor encerra (`final=True`). `iniciar` devolve o
observador de requisições ou `None`. Importar o módulo não inicia nada.

Com observador, o servidor o chama ao fim de cada pedido com `(método, caminho, status, ms, bytes, ip, papel,
user_agent, tab)`: caminho sem consulta e até 300 caracteres; `status` 0 se a conexão caiu; `ms` desde a primeira linha
do pedido até a resposta sair; `ip` válido ou vazio; `papel` `None` sem autenticação; `tab` só se tiver o formato
esperado. Nunca corpo, cookie ou login. Erro do observador vai para o registro uma vez e não afeta o pedido. Sem
observador nada é medido.

`nucleo` só tem funções de leitura:

| Função | Devolve |
|---|---|
| `bloqueios()` | `[{"ip", "ate"}]` dos IPs bloqueados no login agora |
| `rede()` | `{"on", "porta", "enderecos", "dominio"}` (`dominio` é só sim/não) |
| `dwgconv()` | `true` se o conversor DWG próprio existe |
| `backup()` | `{"auto", "intervalo_h", "manter", "tem_destino", "copias", "recente", "ultimo", "espaco"}`; nunca a pasta de destino, o texto de erro ou a senha |

`recente` = `{"data", "bytes", "sem_fiscal"}` da cópia mais nova, ou `null`. `ultimo` = `{"quando", "ok"}` do backup
automático desde que o servidor ligou, ou `null`. `espaco` = `{"unidade", "total", "livre"}` do disco do backup, só se
a pasta for local e existir.

## Acesso
Em todas as rotas: `papel == "maquina"`, ou `papel == "completo"` com `admin` verdadeiro. Todo o resto recebe **403**,
mesmo com o módulo liberado na tela Usuários. No computador principal não há sessão, por isso vale o papel.

## Rotas
| Rota | Regras | Fase |
|---|---|---|
| `GET ao-vivo/<seq>` | `<seq>`: 1 a 12 algarismos ASCII; senão 400. `0` = buffer inteiro. Coletor parado = 503 | 2 |
| `GET historico/<periodo>` | `15min`, `1h`, `24h` ou `7d`; senão 400. Sem gravação = 503 | 4 |
| `POST regra` | `{rev, id, ligada, limite?, duracao_s?}`; 400 fora da faixa, 409 com `rev` velho, 503 arquivo ilegível. Devolve `alertas` | 4 |
| `POST alerta/reconhecer` | `{rev, id}`; 404 se o alerta não está ativo; 409 se a regra mudou depois de `rev`. Devolve `alertas` | 4 |
| outro caminho ou método | 404 | 2 |

## `ao-vivo`
```
{"v": 1, "vida": str, "seq": int, "agora": ms, "prox_ms": int, "parcial": bool, "amostras": [...], "estado": {...}}
```
- `vida` muda a cada partida do coletor: quem vê outra `vida` descarta o seu `seq` e pede `0`.
- `seq`: número da última amostra. `amostras`: as de número maior que o pedido, em ordem. Pedido maior que o `seq`
  atual vale como `0`.
- `agora`: relógio do servidor na resposta, em ms. A idade do dado é `agora - última amostra.t` mais o tempo local
  desde a resposta.
- `prox_ms` (250 a 1100): quanto esperar para a próxima amostra já existir.
- `parcial`: o buffer (900 amostras, 15 min) já não tem a amostra seguinte à pedida; há um buraco.

### Amostra (uma por segundo)
| Campo | Unidade | Fonte |
|---|---|---|
| `s` | número crescente | coletor |
| `t` | ms, relógio do servidor | coletor |
| `dt` | ms reais desde a leitura anterior (relógio monotônico) | coletor |
| `cpu` | % de 0 a 100 | `GetSystemTimes` / `/proc/stat` |
| `nucleos` | lista de % por thread | `NtQuerySystemInformation` classe 8 / `/proc/stat` |
| `mem` | `{"usada", "total"}` em bytes | `GlobalMemoryStatusEx` / `/proc/meminfo` |
| `swap` | `{"usada", "total"}` em bytes | arquivo de paginação / `/proc/meminfo` |
| `rede` | `{"in", "out"}` em bytes por segundo, só placas físicas ativas | `GetIfTable2` / `/proc/net/dev` |
| `disco` | `{"le", "grava"}` em bytes por segundo e `"fila"`, somando todos os discos | PDH `PhysicalDisk(_Total)` / `/proc/diskstats` |
| `req` | `{"n", "erros"}` desde a amostra anterior (erro = status 500 ou mais, ou conexão caída) | gancho |
| `telas` | telas com batimento nos últimos 60 s | gancho |

`null` = sem leitura, nunca zero. A primeira leitura de cada contador só serve de base. Taxa é descartada se o
intervalo ficar fora de 0,2 a 10 s ou se o contador voltar atrás.

### `estado`
Montado pelo coletor a cada segundo e trocado de uma vez. Chaves fixas:

| Chave | Conteúdo | Fase |
|---|---|---|
| `saude` | `{"nota", "avaliado", "titulo", "texto", "perdas": [{"id","nome","pontos","texto"}], "fora": [{"id","nome","motivo"}]}` | 2 |
| `pecas` | `[{"id", "nome", "valor", "nivel"}]`; `nivel`: `ok`, `atencao`, `ruim`, `neutro` | 2 |
| `maquina` | `{"nome", "endereco", "so_local", "threads", "python", "ligado_pc_s", "ligado_servidor_s", "backup"}` | 2 |
| `motor` | `{"disponivel", "rodando": [{"segundos", "limite_s", "parando", "grupos": [{"nome","pecas","largura","altura","chapas"}]}], "fila", "max_rodando", "max_fila"}` | 2 |
| `espaco` | `[{"id": "sistema"/"dados"/"backup", "nome", "total", "livre"}]` | 2 |
| `pastas` | `{"dados_bytes", "backups_bytes"}` | 2 |
| `placas` | `[{"tipo": "cabo"/"wifi"/"outra", "mbps"}]` | 2 |
| `processos` | `[{"id","nome","exe","cpu","memoria","threads","tendencia"}]` | 4 |
| `sessoes` | `{"agora", "pico_hoje", "desde", "maquina", "completo", "chao", "ociosos", "curva": [[hora, telas]], "lista": [{"n","aparelho","papel","ip","desde","modulo","sinal_s","estado","perda","ocioso"}]}` | 3 |
| `rotas` | `[{"metodo","rota","p95","n","por_min","erros"}]` | 3 |
| `caminho` | `{"req_s", "simultaneos", "grupos": [{"papel","telas","perda"}], "etapas": [{"id","nome","p95","n","ultimo_ms"}]}` | 3 |
| `erros` | `[{"metodo","rota","status","vezes","ultimo"}]` | 3 |
| `seguranca` | `{"entradas","erradas","bloqueadas_hoje","bloqueados": [{"ip","ate"}], "rede": {"on","porta","dominio"}, "eventos": [{"t","tipo","ip"}]}` | 3 |
| `eventos`, `eventos_hoje` | `[{"id","t","tipo","texto"}]` (os 9 mais novos) e o total do dia | 3 |
| `calor` | `{"desde", "linhas": [{"dia", "horas": [média em ms ou null x 24]}], "pior": {"dia","hora","ms"}, "melhor": {...}}` | 3 |
| `gargalos` | `[{"id","nivel","titulo","medida","texto","sugestao","impacto","desde"}]` | 4 |
| `alertas` | `{"rev", "ativos": [{"id","regra","nivel","titulo","texto","desde","reconhecido","sem_leitura"}], "regras": [{"id","nome","ligada","limite","duracao_s","min","max","som"}], "historico": [{"regra","titulo","de","ate","motivo"}], "aviso"}` | 4 |
| `hardware` | `{"discos": [{"nome","tipo","tamanho","estado","desgaste","horas","temperatura","erros"}], "energia": {"na_tomada","bateria_pct","autonomia_min","nobreak"}}` | 4 |
| `integridade` | `{"store": {"bytes","gravado","valido","bak"}, "dados": {"arquivos","bytes"}, "logs": {"arquivos","bytes","limite"}, "backup": {...}, "restauracao": null, "linhas_ruins"}` | 4 |
| `capacidade` | `{"itens": [{"id","nome","valor","pct","marca","texto"}], "resumo", "dias"}` | 4 |
| `disponibilidade` | `{"dias": [{"data","estado","eventos"}], "pct", "quedas", "quedas_s", "reinicios", "media_volta_s", "incidentes"}` | 4 |
| `indisponivel` | `{<id>: <motivo em português>}` | 2 |

### Saúde
`nota = arredonda(100 * (1 - soma das perdas / soma dos pesos avaliados))`, só com itens que têm dado. Com menos de
50 pontos avaliados, `nota` é `null`. Item numérico com limite `L`: `perda = peso * limita((valor - 0,8L) / (0,2L), 0, 1)`.

| `id` | Peso | Valor | L | Fase |
|---|---|---|---|---|
| `cpu` | 20 | média dos últimos 60 s (mínimo 5 leituras) | 85 % | 2 |
| `memoria` | 20 | agora | 90 % | 2 |
| `api` | 20 | p95 dos últimos 5 minutos (por minuto cheio; mínimo 20 pedidos), sem as rotas longas | 300 ms | 3 |
| `disco` | 15 | o mais cheio entre dados e sistema | 90 % | 2 |
| `backup` | 10 | automático ligado: 0 em dia, 10 se falhou ou atrasou. Desligado: fora | – | 2 |
| `estado_disco` | 10 | Healthy 0, Warning 5, Unhealthy 10, outro: fora | – | 4 |
| `sinal` | 5 | pior aparelho em 5 min (mínimo 20 batimentos esperados) | 2 % | 3 |

Desligar uma regra de alerta cala o aviso, mas não muda a nota. Atrasado = sem cópia, ou a mais nova com mais de
`intervalo_h` + 1 h.

Título: `nota` ≥ 85 "Estável. Tudo respondendo." (com desconto: "Estável. Atenção a: <item que mais pesou>.");
70 a 84 "Estável, com ponto de atenção."; abaixo disso "Sobrecarregado agora."; sem nota: "Coletando dados.".

## `historico` (fase 4)
```
{"v": 1, "periodo": str, "passo_s": int, "de": ms, "ate": ms, "pontos": [...], "lacunas": [[ms, ms]],
 "rotas": [...], "nucleo": {"pico", "media"}}
```
| `periodo` | Cobre | `passo_s` | Lê de |
|---|---|---|---|
| `15min` | 15 min | 60 | minutos |
| `1h` | 1 h | 60 | minutos |
| `24h` | 24 h | 300 | minutos |
| `7d` | 7 dias | 3600 | horas e os minutos da hora atual |

Em `pontos`, dois números são `[média, pico]`: `{"t", "cpu", "mem", "rede_in", "rede_out", "disco_le", "disco_grava",
"telas", "p50", "p95", "p99", "n", "erros"}`. Percentil só com 20 pedidos ou mais no ponto. Série sem leitura é `null`.
`lacunas`: trechos de mais de um passo e meio sem registro. `rotas`: o formato de `estado.rotas`, somando o período.
`nucleo`: pico e média do processador no período.

## O que é gravado (fase 4)
Tudo dentro de `data/`. A pasta `data/monitoramento/` **não entra no backup** e não volta numa restauração; o arquivo
`data/monitoramento.json` (regras) entra no backup, como o dos outros módulos.

| Arquivo | Conteúdo | Teto |
|---|---|---|
| `monitoramento/minutos.jsonl` | um registro por minuto, com o histograma de tempos por rota (usados os de 24 h) | 6 MiB |
| `monitoramento/horas.jsonl` | um registro por hora fechada (usados os de 30 dias) | 4,25 MiB |
| `monitoramento/batimentos.jsonl` | `inicio`, `batimento` (a cada 60 s) e `parada`; `sono` e `lento` só quando há | 5 MiB |
| `monitoramento/alertas.jsonl` | cada alerta que abriu ou fechou | 0,5 MiB |
| `monitoramento.json` | `{"rev", "regras": {<id>: {"ligada","limite","duracao_s","_rv"}}}` | – |

Passando de 90% do teto o arquivo é reescrito com os 70% mais novos; com a maior cópia temporária o total não passa de
20 MB. A poda é por tamanho, e a leitura filtra pela idade. O que sobra de uma poda guarda mais de 30 dias de batimentos
de um computador ligado o dia todo, 24 h de minutos com até 20 rotas em uso e 30 dias de horas com até 16; acima disso
os períodos de 24 h e 7 dias começam mais tarde (o trecho aparece como lacuna). Uma última linha sem fim (queda no meio da gravação) é
ignorada; outra linha ilegível é pulada e contada em `integridade.linhas_ruins`. Os registros usam trava própria; só as
regras usam `store.LOCK`. Nada de nome de usuário, token, corpo de pedido ou conteúdo de arquivo é gravado.

### Disponibilidade
Do que os batimentos mostram, nos últimos 30 dias:

| Situação | Vira |
|---|---|
| partida sem `parada` antes | **queda**, qualquer que seja o tempo (Gerenciador de Tarefas e falta de luz caem aqui) |
| mais de 150 s sem batimento na mesma execução | **queda** (`Computador suspenso.` se ele dormiu a maior parte) |
| `parada` e volta em até 15 min | **reinício** |
| `parada` e volta depois disso | **desligado de propósito**: não é queda e fica fora do percentual |
| relógio que voltou | não vira intervalo |

A duração de uma queda vai do **último batimento** até a volta, então pode incluir até 60 s em que o servidor ainda
estava no ar. `pct` = no ar / (no ar + quedas + reinícios), do primeiro batimento até agora, ou `null` sem registro.
`media_volta_s` = média de quedas e reinícios. `estado` do dia: o pior entre `queda`, `lento` e `reinicio`; senão
`no_ar`, `desligado` ou `sem_dados` (antes do primeiro registro). Minuto lento = p95 da API acima do limite da regra.
`incidentes`: os 6 mais novos.

### Alertas
| `id` | Dispara | Encerra | Faixa do limite |
|---|---|---|---|
| `cpu` | média de 60 s acima de 85% por 300 s | abaixo de 80% por 60 s | 50–100 |
| `memoria` (som) | acima de 90% por 60 s | abaixo de 85% por 60 s | 50–99 |
| `api` | p95 acima de 300 ms por 60 s | abaixo de 240 ms por 60 s | 50–10000 |
| `sinal` | perda acima de 2% por 60 s | abaixo de 1% por 60 s | 1–50 |
| `disco` (som) | acima de 90% por 60 s | abaixo de 88% por 60 s | 50–99 |
| `estado_disco` (som) | disco que não está `Healthy` | `Healthy` | sim ou não |
| `backup` (som) | automático falhou ou atrasou | em dia | sim ou não |

A duração vai de 10 s a 1 h e a saída acompanha o limite na mesma proporção. Sem leitura não dispara nem encerra (o
alerta ativo mostra `sem_leitura`). Desligar a regra encerra o alerta. Reconhecer vale só para aquele disparo.
`historico` (10 mais novos) tem o motivo: `voltou ao normal`, `regra desligada`, `servidor reiniciado` ou
`monitoramento recarregado`. Os alertas só são avaliados com o servidor no ar e só aparecem para quem está com a tela
aberta; não há mensagem para fora.

### Gargalos
Só aparece com a evidência medida; sem dado suficiente o detector fica calado. `impacto` de 0 a 100 ordena a lista.

| `id` | Condição |
|---|---|
| `encaixe` | encaixe rodando, CPU de 85% ou mais e p95 1,5 vez o p95 sem encaixe (20 pedidos de cada lado), por 30 s |
| `gravacoes` | 2 ou mais gravações dos dados ao mesmo tempo e p95 delas acima de 300 ms em 5 min |
| `antivirus` | antivírus com 10% ou mais da CPU no mesmo minuto de gravação lenta, em 3 dos últimos 10 min ("coincidiu") |
| `sinal` | um aparelho com perda acima de 2% em 5 min |
| `memoria` | memória do `server.py` subindo 10 MiB por dia ou mais, 48 h de dados na mesma execução e R² 0,7 |
| `disco` | com 7 dias de dados, a reta chega a 90% em até 90 dias |

Os limites dos detectores são fixos: mudar uma regra de alerta não muda os gargalos.

### Capacidade
Disco e memória no pico só ganham previsão com 7 dias de registros (antes: "Coletando dados · X de 7 dias."). Encaixes:
uso real dos 2 que rodam e 6 na fila. Telas: o teto só aparece com 5 horas medidas e uma relação clara entre telas e
tempo de resposta (inclinação positiva e R² 0,5); senão "Sem base para estimar o teto.".

## Máquina (fase 4)
- **Processos**, a cada 1 s: Windows por `NtQuerySystemInformation` classe 5 (sem abrir processo algum, então o
  antivírus aparece); Linux por `/proc/<pid>/stat`. Juntos por papel: `servidor` (o próprio PID), `motor`, `antivirus`,
  `dwgconv`, `janela`, `outros`. `cpu` = % da máquina inteira; `memoria` = parte privada em uso (Windows), em bytes.
  `tendencia` do servidor só com 48 h de registros.
- **Discos**, a cada 10 min: `Get-PhysicalDisk` (limite de 15 s, sem janela). Sem administrador o Windows não informa
  desgaste, horas, temperatura nem erros: vêm `null`. No Linux, indisponível.
- **Energia**, a cada 30 s: `GetSystemPowerStatus`. `nobreak` = o Windows mostra uma bateria.
- **Integridade:** `store.json` (tamanho, data, `.bak`; JSON conferido a cada 10 min), arquivos de `data/` sem as cópias
  diárias, registros do servidor e backup. `restauracao` é sempre `null`: nenhum teste de restauração é registrado.

## Tela
- O período escolhido (padrão 15 min, ao vivo) muda o gráfico de consumo, o tráfego e as rotas; é buscado de novo a cada
  minuto. Os cartões continuam ao vivo.
- A linha pontilhada do gráfico segue o limite da regra `cpu`.
- Som: desligado até a pessoa ativar, guardado no navegador (`monitoramento-som`). Toca uma vez por alerta novo de regra
  com som. "Silenciar por 1 h" (`monitoramento-silencio`) cala tudo menos o `backup`.
- "Exportar relatório": CSV montado no navegador com o que está na tela; célula começando com `= + - @` ganha `'`.

## Pedidos (fase 3)
Em memória, desde que o servidor ligou (`desde`); os registros por minuto guardam os tempos por rota (fase 4). Os pedidos do próprio módulo ficam
fora de tudo. Nada disso sabe o nome de quem usa: só IP, papel e tipo de aparelho.

**Rota:** o caminho sem identificadores, por tabela fechada (`/api/nest/poll/:id`, `/api/project/:id`). Em
`/api/local/<modulo>/` ficam até duas palavras; o resto vira `:id`. Endereço desconhecido ou 404 vira `outras`; teto
de 60 rotas. Rotas longas (`dwg`, `cdr`, `eps`, `dxf-dwg`, `nest/start`, `login`, `backup`) não entram no tempo da
API, no mapa de calor nem nos avisos de lentidão.

**Tabela de rotas:** só `/api/`, últimos 15 minutos, as 10 mais lentas; `por_min` pelo tempo coberto (1 a 15 min);
`erros` na última hora. Linha sem 20 pedidos tem `p95: null` ("poucos dados").

**Percentis:** histograma de faixas em progressão de 1,15, de 0,5 ms a 120 s. A resposta é o limite de cima da faixa:
nunca abaixo do valor real e até 15% acima. 0,5 quer dizer "0,5 ms ou menos"; acima de 120000, "mais de 120 s". O
tempo inclui receber o corpo e enviar a resposta, então rede lenta aparece nele. A etapa `motor` usa a duração dos
encaixes que terminaram bem (exata, só com 20 ou mais).

**Telas:** uma por aba que manda `/api/presence` (a cada 5 s, só quando visível). `estado`: `ativo` até 10 s sem
batimento, `sem_sinal` até 60 s ("rede caiu ou aba escondida"), `ausente` até 10 min, depois sai. Ativas (contam em
`agora`) = até 60 s. `perda` = faltaram / (faltaram + recebidos) em 5 min, com 20 ou mais esperados: um intervalo de
10 a 60 s conta `arredonda(intervalo/5) - 1` faltas quando a tela volta; acima disso é ausência. Batimento a menos de
4 s do anterior contado não dilui a conta. `ocioso` = 10 min sem `POST` que não seja o de presença. `modulo` = último
módulo usado (o `GET` não leva a aba: só vale se houver uma única tela daquele IP e navegador). `n` é um número local;
o identificador da aba nunca sai.

**Caminho:** `req_s` nos últimos 10 s; `simultaneos` = maior sobreposição no último minuto.

**Segurança:** status do `POST /api/login` hoje: 200 entrada, 401 senha errada, 429 bloqueado. `bloqueados` = lista de
agora (o bloqueio dura 5 min).

**Erros:** status 500 ou mais, ou 0, nas últimas 24 h, agrupados por método, rota e status; sem a mensagem.

**Registro ao vivo:** erro, pedido acima de 300 ms (um por rota a cada 10 s), entrada, começo e fim de encaixe e
backup automático. `tipo`: `erro`, `lento`, `entrada`, `motor`, `backup`.

**Mapa de calor:** média em ms por dia da semana e hora, últimos 7 dias (a partida traz de volta o que foi gravado), só
horas com 5 pedidos ou mais.
