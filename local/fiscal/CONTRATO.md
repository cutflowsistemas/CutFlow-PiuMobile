# Módulo Fiscal: contrato do backend

Porte em Python do backend do `nay-fiscal` (consultado numa cópia local, só leitura;
os caminhos "original" abaixo são de `apps/api/src`). Em dúvida de comportamento, vale o original; em dúvida de nome,
assinatura ou formato entre módulos, vale este arquivo e o [contrato.json](contrato.json) (pedidos, respostas,
erros, DTOs e colunas em formato de máquina; o teste `ContratoTests` confere os dois com o código).

## 1. Regras gerais

- Python 3.10+ (o CI usa 3.12), só biblioteca padrão. Pasta plana `local/fiscal`; módulos irmãos com prefixo
  `fiscal_`, importados pelo nome (`import fiscal_db`). Nunca `import api` (todo módulo local tem um `api.py`).
- Dinheiro em **centavos inteiros** no banco, reais (float) nas funções e respostas. Datas em **ms desde 1970** no
  banco e entre funções; **ISO** (`fiscal_num.iso`) nas respostas. Fuso fixo -03:00.
- Respostas com as chaves camelCase dos DTOs; booleanos como `bool` (o SQLite devolve 0/1).
- Mensagens ao usuário copiadas do original, letra por letra.

## 2. Transporte e erros

- A tela chama sempre `POST /api/local/fiscal/<caminho original sem "/api/">` com `{"m": método, "q": {textos},
  "b": corpo ou null}` e recebe `{"data": ...}`. `GET /api/local/fiscal` devolve `{"rev": n}`.
- Sucesso é sempre 200 (o original usava 201 em criações). Erro: status HTTP e a mensagem em texto puro.
- Envio: `b = {"clientId", "files": [{"name", "b64"}]}`. Download: `data = {"file": {"name", "mime", "b64"},
  "truncatedAt": n|null}`. PDF: `GET notes/:id/pdf.html` devolve `data = {"html": "..."}`.

| Situação | Resposta |
|---|---|
| entrada fora do formato (o ZodError do original) | 400 `Dados inválidos.` (`fiscal_db.invalid()`), sem lista de campos |
| registro inexistente onde o original usava `OrThrow` | 404 `Registro não encontrado.` (`fiscal_db.not_found()`) |
| caminho ou método fora da tabela | 404 `Não encontrado.` |
| parâmetro do caminho com mais de 100 caracteres | 414 `'/api/<caminho>' is exceeding the max param length` (texto do roteador original) |
| sem permissão / só administrador | 403 `Seu perfil não tem acesso a esta área.` / `Só administradores do escritório podem fazer isso.` |
| limite de pedidos | 429 `Rate limit exceeded, retry in 1 minute` (texto do original; "N seconds" no fim da janela) |
| corpo JSON acima de 1 MB (menos no envio) | 413 `Request body is too large` |
| função de rota ainda não escrita | 501 `Função ainda não disponível.` |
| qualquer exceção que não seja `ApiError` | vai para o registro; 500 `Algo deu errado no servidor. Tente de novo.` |

Todo pedido que abre o banco roda com `store.LOCK` segurado, do `open_db()` ao `close()` e à subida da rev: a
restauração de backup troca o `fiscal.db` com a mesma trava. Rota `network` (a consulta de CNPJ) é conferida sob a
trava, mas a função roda fora dela e recebe `req.db = None`. Tarefa em segundo plano usa `fiscal_jobs.session()`,
que segura a mesma trava. Ler XML e SPED é lento: a tarefa lê **fora** da sessão e abre a sessão só para consultar e
gravar (cada abertura confere de novo o banco e o status da linha). XML guardado lido antes vai em `lidos`, com o
próprio texto como chave: se mudou nesse meio tempo, é lido de novo. A subida da rev (`fiscal_jobs.bump`) também é
feita sob a trava.

A `api.py` confere, nesta ordem: aparelho do chão, envelope, rota, parâmetro do caminho (até 100 caracteres), limite,
tamanho, vínculo, permissões, função. Limite: 600 por minuto somando as rotas sem limite próprio; contado por usuário
(no original, por IP), antes da permissão. `GET` da rev não conta. Nos testes, `api.reset_rate_limits()`.

## 3. O que a função de rota recebe

```python
def nome(req):            # req: api.Request(db, me, params, q, b)
    return {...}          # vira {"data": ...}; NaN e infinito viram null
```

- `req.db`: `sqlite3.Connection` do pedido (`row_factory = sqlite3.Row`, autocommit). Não feche. Mais de um comando
  que precise valer junto: `with fiscal_db.tx(req.db):` (aninhável).
- `req.me`: UserDTO de quem pede. `req.params`: `{"id": ...}` / `{"cnpj": ...}` já decodificados. `req.q`: dict de
  **textos** (valide: pode vir qualquer coisa do JSON). `req.b`: o corpo, de qualquer tipo, ou `None`.
- A permissão da tabela já foi conferida. Conferências extras (ex.: `clientes.gerenciar` no envio) olham
  `req.me["permissions"]`.
- A `api.py` sobe a rev depois das rotas que gravam (todo método menos `GET`, menos `ia/ask`). **Tarefa em segundo
  plano** mexe no banco dentro de `fiscal_jobs.session()` (conexão curta com `store.LOCK`) e sobe a rev com
  `fiscal_jobs.bump()`.

### fiscal_db

```
ApiError(status, message); invalid(); not_found(); LOG
open_db() -> Connection (quem chama fecha); db_path(); forget()
tx(db); insert(db, tabela, dict) -> id; update(db, tabela, id, dict) -> linhas; one(db, sql, args) -> dict|None
rows(db, sql, args) -> [dict]; new_id(); now_ms(); read_rev(); bump_rev()
scope_query(q) -> {clientId?, from?, to?, direction?}              # ScopeQuery: 400 "Dados inválidos."
period(q) -> (de_ms|None, ate_ms|None)                             # periodWhere: 400 "Data inválida. Use AAAA-MM-DD."
scope_sql(q, alias="") -> (condições, valores)                     # período e direção sobre Document
int_query(q, nome, padrão, min, max) -> int; enum_query(q, nome, valores, padrão=None)
safe_json(texto, fallback); SEV_ORDER; counterpart(doc) -> {name, cnpj}; service_summary(json) -> dict|None
action_label(direction, action, severity) -> str
```

Ordem do original numa consulta: `scope_query` (ou a validação própria), depois `own_client`, depois `period`.

### fiscal_num

```
to_number(v) -> float            # Number() do JS (texto ruim = NaN; "" e None = 0)
js_round(x); to_fixed(x, casas)
to_cents(reais) -> int; from_cents(c) -> float; to_db(dict, campos); from_db(row, campos) -> dict
DOC_MONEY, ITEM_MONEY
fmt_number(v, min=0, max=3)      # toLocaleString('pt-BR'); "R$ " + fmt_number(v, 2, 2) onde o original escreve assim
fmt_brl(v)                       # estilo currency (com U+00A0), usado no PDF
fmt_pct(v, max=2)
parse_date(texto) -> ms|None     # new Date(); só ISO; só a data = UTC; sem fuso = -03:00
day_start("AAAA-MM-DD") -> ms; iso(ms); date_br(ms); time_br(ms)
json_dumps(obj) (JSON.stringify: NaN vira null); json_safe(obj)
```

### fiscal_perm

```
SCREENS, ACTIONS, ALL_PERMISSIONS, MACHINE_ID="maquina", MACHINE_NAME, OFFICE_ID="cutflow", OFFICE_NAME
load_me(db, ctx) -> (UserDTO, vinculado); require(me, perms, admin=False)
own_client(db, client_id) -> dict   # ownClient: "Cliente inválido." / "Escolha um cliente." / "Cliente não encontrado."
cutflow_users(db) -> [{id, login, nome, admin, chao, ativo, criado, binding: linha de UserBinding|None}]
user_id(login, marca) -> str; id_of(usuario) -> str; user_name(uid) -> str   # autor de envios (authorName)
```

## 4. Quem pode o quê

O `server.py` entrega em `ctx`: `usuario` (login ou None), `nome`, `admin` (bool), `papel`
(`maquina` | `completo` | `operador`). No computador principal não há sessão: `usuario` e `nome` None e `admin` False;
quem vale é o `papel`.

| Quem | `me.role` | Permissões |
|---|---|---|
| computador principal (`maquina`) | OWNER | todas; gravado como "Computador principal" (`id` "maquina") |
| administrador do CutFlow | OWNER | todas; não pode ser rebaixado nem desativado no Fiscal |
| vínculo ativo ADMIN (ou OWNER) | o do vínculo | todas |
| vínculo ativo ANALISTA com perfil | ANALISTA | as do perfil (ilegíveis = nenhuma) |
| sem vínculo, vínculo inativo ou analista sem perfil | ANALISTA | nenhuma: só `me` responde; o resto, inclusive a rev, 403 |
| aparelho do chão (`operador`) ou papel desconhecido | - | 403 em tudo |

`UserDTO`: `email` é o login do CutFlow, `officeId` "cutflow", `officeName` "CutFlow", `mustChangePassword` false.
O vínculo é de um **cadastro**: `UserBinding.id = id_of(u) = user_id(login, marca)`, em que a marca é o `id`
aleatório que o `usuarios.py` grava na criação (cadastro antigo, sem `id`: a data `criado`). Trocar senha ou nome não
muda o id; login excluído e criado de novo não herda, nem no mesmo minuto. O `usuarios.json` é só lido.

## 5. Rotas

Pedido, resposta e erros de cada uma: [contrato.json](contrato.json). Todo `auth/*` do original (login, refresh,
logout, logout-all, change-password) fica de fora.

| Rota | Função | Permissão | Limite |
|---|---|---|---|
| GET `health` | `api:health` | - | geral |
| GET `me` | `api:me` | - (responde sem vínculo) | geral |
| GET `notifications` | `fiscal_avisos:list_notifications` | - | geral |
| POST `notifications/read` | `fiscal_avisos:mark_read` | - | geral |
| POST `ia/ask` | `fiscal_diag:ask` | ia | 30/min |
| GET `credits` | `fiscal_painel:credits` | creditos | geral |
| GET `dashboard` | `fiscal_painel:dashboard` | inicio | geral |
| GET `nfse/summary` | `fiscal_painel:nfse_summary` | nfse | geral |
| GET `notes` | `fiscal_notas:list_notes` | notas | geral |
| GET `notes/:id` | `fiscal_notas:get_note` | notas | geral |
| GET `notes/:id/pdf.html` | `fiscal_pdf:note_html` | notas | geral |
| DELETE `notes/:id` | `fiscal_wipe:delete_note` | dados.apagar | geral |
| GET `audit/rules` | `fiscal_audit:rule_groups` | auditoria | geral |
| GET `audit/suppliers` | `fiscal_audit:supplier_groups` | auditoria | geral |
| POST `audit/run` | `fiscal_audit:run_audit` | auditoria, auditoria.rodar | geral |
| GET `audit/runs/:id` | `fiscal_audit:get_run` | auditoria | geral |
| GET `audit/export` | `fiscal_export:export_report` | auditoria | geral |
| POST `uploads` | `fiscal_ingest:create_uploads` | importar | 30/min |
| GET `uploads` | `fiscal_ingest:list_uploads` | importar | geral |
| GET `uploads/:id` | `fiscal_ingest:get_upload` | importar | geral |
| GET `sped` | `fiscal_sped:list_sped` | auditoria | geral |
| GET `sped/:id` | `fiscal_sped:get_sped` | auditoria | geral |
| GET `cnpj/:cnpj` | `fiscal_cnpj:lookup_route` | clientes.gerenciar | 20/min |
| GET `clients` | `fiscal_clientes:list_clients` | - | geral |
| POST `clients` | `fiscal_clientes:create_client` | clientes.gerenciar | geral |
| PATCH `clients/:id` | `fiscal_clientes:update_client` | clientes.gerenciar | geral |
| DELETE `clients/:id` | `fiscal_clientes:delete_client` | dados.apagar | geral |
| DELETE `clients/:id/documents` | `fiscal_wipe:wipe_client` | dados.apagar | geral |
| DELETE `data/documents` | `fiscal_wipe:wipe_all` | dados.apagar | geral |
| GET `admin/summary` | `fiscal_wipe:summary` | dados.apagar | geral |
| GET `admin/users` | `fiscal_team:list_users` | gestao | geral |
| POST `admin/users` | `fiscal_team:create_user` | gestao, não ser analista | geral |
| PATCH `admin/users/:id` | `fiscal_team:update_user` | gestao, não ser analista | geral |
| GET `admin/profiles` | `fiscal_team:list_profiles` | gestao | geral |
| POST `admin/profiles` | `fiscal_team:create_profile` | gestao, não ser analista | geral |
| PUT `admin/profiles/:id` | `fiscal_team:update_profile` | gestao, não ser analista | geral |
| DELETE `admin/profiles/:id` | `fiscal_team:delete_profile` | gestao, não ser analista | geral |

## 6. Banco

`data/fiscal.db` (`store.data_dir()`), SQLite em WAL, `foreign_keys` ligado, uma conexão por pedido. Tabelas e
colunas com os nomes do `schema.prisma`; colunas no contrato.json.

| Tabela | Únicos e índices | Ao apagar o pai |
|---|---|---|
| Profile | - | - |
| UserBinding (era User) | (profileId) | Profile: `profileId` vira NULL |
| DocumentEvent | (createdAt), (clientId, key) | sem ligação: o histórico fica |
| Client | cnpj | - |
| Establishment | (clientId) | Client: cascata |
| Upload | (createdAt), (clientId) | Client: cascata |
| Document | (clientId, key); (clientId, issuedAt), (clientId, direction, verdict), (clientId, status), (key), (uploadId) | Client: cascata; Upload: `uploadId` NULL |
| DocumentItem | (documentId) | Document: cascata |
| Rule | code | - |
| Finding | (documentId, severity), (ruleCode, severity), (itemId) | Document e DocumentItem: cascata |
| AuditRun | (clientId, status) | Client: cascata |
| Notification | (createdAt) | - |
| NotificationRead | PK (notificationId, userId) | Notification: cascata |
| SpedFile | (clientId, createdAt) | Client: cascata |
| SpedDivergence | (spedFileId, kind) | SpedFile: cascata |

- Sem `Office`, `RefreshToken`, `LoginAttempt` e sem colunas `officeId` (um escritório: este CutFlow). Onde um DTO
  traz `officeId`, responda "cutflow". Isolamento entre escritórios vira "id inexistente = 404".
- Toda chave estrangeira tem índice (o teste confere): sem ele a cascata varre a tabela filha com o `store.LOCK` preso.
- `secure_delete` ligado em toda conexão. Apagar em massa (um cliente, o cadastro dele, tudo) chama
  `fiscal_db.compact(db)` depois da transação: `VACUUM` e `wal_checkpoint(TRUNCATE)`, no mesmo arquivo, sob a trava do
  pedido; se falhar, só vai para o registro. Apagar uma nota não compacta.
- `userId` (Upload, DocumentEvent, Notification, NotificationRead) guarda `me["id"]`.
- `id` sempre por `fiscal_db.insert` (ids crescem com a criação: `ORDER BY x, id` desempata como o cuid). Achados e
  listas sem `orderBy` no original: `ORDER BY rowid`.
- `contains` do Prisma no SQLite: `LIKE ?` sem escape, como no original (`%` e `_` digitados valem como curingas).
- `NOT NULL` recusa NaN (o SQLite grava NaN como NULL): nota com `qty`, `unitValue` ou alíquota ilegível falha só
  naquele arquivo.
- Esquema versionado por `PRAGMA user_version`: mudança = novo script em `fiscal_db.MIGRATIONS` (nunca editar um
  publicado); antes de migrar um banco existente sai a cópia `fiscal.vN.bak`.
- Primeira abertura de cada banco: `fiscal_jobs.recover(db)` e `fiscal_rules.sync(db)`, quando o módulo existe.
- **Backup e restauração (B4):** copiar com a API de backup do `sqlite3` (nunca o arquivo solto, por causa do WAL).
  Nada fica aberto entre pedidos, então o arquivo pode ser trocado (levando `-wal`, `-shm` e `-journal` juntos); um
  arquivo novo no lugar é preparado de novo na abertura seguinte. Quem mantiver conexão em tarefa longa segura o
  arquivo no Windows. `fiscal_db.forget()` força preparar de novo (conteúdo restaurado no mesmo arquivo).
  Banco danificado ou acima do teto fica de fora (arquivo `-sem-fiscal.cfbak`, com aviso); restaurar esse backup não
  toca no banco atual.

## 7. Estruturas compartilhadas

Todas são `dict` com as chaves do original.

**ParsedDocument** (`xml/nfe-parser.ts`):

```
kind: "documento"; model: "55"|"65"|"57"|"NFSE" (o texto de ide.mod); key, number, series: str; tpNF: "0"|"1"
issuedAt: ms; exitAt: ms|None; protocolAt: ms|None; natOp: str
emitter:   {cnpj, name, city, cityCode, uf, crt: str|None, street, number, complement, district, cep, ie}
recipient: igual, sem crt                     (na NFS-e as duas partes têm também "im")
total, vProd, vFrete, vSeg, vDesc, vOutro, vIpi, vBc, vIcms, vPis, vCofins, vIbs, vCbs: float em reais (pode ser NaN)
modFrete: str|None; additionalInfo: str; cStat: str|None; protocol: str|None
items: [ParsedItem]; xml: str; nfse: NfseData  (a chave só existe na NFS-e)
```

**ParsedItem**: `n: int, code, description, ncm, cfop, unit: str, qty, unitValue, total: float,
icmsTable: "CST"|"CSOSN"|None, cstIcms: str|None, vIcms, cstPis: str|None, vPis, cstCofins: str|None, vCofins,
hasIbsCbs: bool, cstIbsCbs: str|None, cClassTrib: str|None, pIbs, vIbs, pCbs, vCbs`.

**NfseData** (`xml/nfse-parser.ts`): os campos do `NfseDetailDTO` no contrato.json. Gravado em `Document.nfse` com
`fiscal_num.json_dumps`.

**ParsedCancelEvent**: `{"kind": "cancelamento", "key": str}`.

**RuleSeed** (`engine/catalog.ts`): `code, field, title: str, kind: "tecnica"|"tributaria", mode: str,
state: "publicada"|"interpretada", severity: "erro"|"atencao"|"a_verificar", definition: dict, description, what, why,
how: str, fixTag: str|None, legalBasis: str, action: "cancelar_reemitir"|"conferir"`. Na tabela `Rule`, `definition` é
texto JSON.

**EngineFinding**: `{ruleCode, field, kind, severity: "erro"|"atencao"|"a_verificar"|"ok", observed, expected,
itemN: int|None}`. **ClientContext**: `{cnpjRoot, cityCode: str|None, city: str|None}`.

**SpedParsed** (`services/sped/parse.ts`): `{header: {cnpj, name, uf, start: ms, end: ms}, entries: [{line, operation,
codSit, series, number, key, issuedAt: ms|None, totalCents, icmsCents}], ignored: int}`.
**DocLite**: `{id, key, number, totalCents, icmsCents, direction, cancelled: bool}`. **Divergence**: `{kind, key,
number, documentId: str|None, sped: str, xml: str}`.

**Nota carregada** (`services/note.ts`): `{"doc": {colunas de Document, dinheiro em reais, cancelled bool, "items":
[colunas de DocumentItem, dinheiro em reais, hasIbsCbs bool, por n], "findings": [colunas de Finding, por rowid]},
"checks": [FindingDTO]}` (checks por severidade e item; os "ok" repetidos da mesma regra viram um).

## 8. Arquivos por tarefa e funções públicas

Funções de rota (seção 5) recebem `req`. As demais assinaturas abaixo são o que um módulo pode esperar do outro.
Auxiliares internos ficam a critério de quem escreve. Cada tarefa cria o seu arquivo de teste e, ao entrar no escopo
crítico, a sua linha em `CRITICO` no `qa.py` (arquivo compartilhado: combinar com a integração).

### B1 XML (`test_fiscal_xml.py`)

```
fiscal_xml:  assert_safe_xml(xml)               # ValueError "XML grande demais." (> 5 MB de texto) /
                                                #            "XML com DOCTYPE/ENTITY não é aceito."
             parse_xml(xml) -> dict             # como o fast-xml-parser configurado no original: sem namespace,
                                                # atributos "@nome", valores em texto, "det" e "infQ" sempre listas,
                                                # BOM aceito; o leitor original é tolerante
             opt_date(v) -> ms|None; req_date(v, campo) -> ms   # "{campo} ausente ou inválida no XML"
                                                # (aqui para nfe e nfse não se importarem em círculo)
fiscal_nfe:  parse_fiscal_xml(xml) -> ParsedDocument|ParsedCancelEvent   # erros: ValueError com o texto do original
             access_key_dv(key43) -> int
fiscal_nfse: parse_nfse(doc, xml) -> ParsedDocument; nfse_cancel_key(doc) -> str|None
```

### B2 Regras (`test_fiscal_regras.py`)

```
fiscal_catalog:    REFORMA (dict do shared), INICIO_REFORMA (ms), CCLASS_REMESSA, CCLASS_ZFM, MAPA_CCLASS_POR_CFOP,
                   MATRIZ_VENDA, RULES: [RuleSeed] (21, com action; textos idênticos)
fiscal_iss:        ISS_MUNICIPAL, ISS_PISO_LC116, ISS_TETO_LC116
                   faixa_iss(city_code, service_code, simples_option, tabela=None) -> {min, max, origem, semPiso}
                   julgar_aliquota(rate, faixa) -> "ok"|"erro"|"a_verificar"
fiscal_rules_nfse: audit_nfse(doc, push, cancelled=False) -> status; push(code, severity, observed, expected, item_n=None)
fiscal_rules:      audit_document(doc, rules, ctx, cancelled=False) -> {"findings": [EngineFinding], "status"}
                   verdict_for(direction, status, findings, rules) -> str
                   sync(db) -> int          # cria e atualiza a tabela Rule pelo catálogo, sem mexer em "active"
                   rule_map(db) -> {code: linha}; active_rules(db) -> [RuleSeed]; to_rule_seed(linha)
fiscal_acoes:      (engine/actions.ts e services/present.ts)
                   CANCELAR_REEMITIR, action_for(code), CCE_EXPLICACAO
                   present_finding(achado, regra|None, item|None, doc) -> FindingDTO   # linhas do banco; doc pode
                                                                                       # vir sem "xml" (exportação)
                   supplier_message(doc, checks, cce_note) -> str|None
```

### B3 Cadastros (`test_fiscal_cadastro.py`)

```
fiscal_clientes: list_clients, create_client, update_client, delete_client           (req)
fiscal_cnpj:     only_digits(s); cnpj_valido(raw); lookup_cnpj(cnpj, abrir=urllib.request.urlopen) -> dto|None
                 lookup_route(req)       # só o CNPJ sai: BrasilAPI, 10 s, User-Agent do original; testes sem rede
fiscal_team:     list_users, create_user, update_user, list_profiles, create_profile, update_profile, delete_profile (req)
fiscal_avisos:   create_notification(db, type, title, message, severity="INFO", user_id=None, link=None) -> id
                 list_notifications(req), mark_read(req)
fiscal_wipe:     wipe_client_data(db, client_ids=None) -> {documents, items, findings, uploads, auditRuns}
                 delete_note, wipe_client, wipe_all, summary                          (req)
```

Usuários (Gestão), a partir de `fiscal_perm.cutflow_users`:
- `list_users`: todos menos os aparelhos do chão (que não são administradores), por nome. Administrador do CutFlow:
  `role` OWNER, sem perfil. Os demais: papel e perfil do vínculo; sem vínculo, ANALISTA sem perfil.
  `active` = ativo no CutFlow e no vínculo. `createdAt` = `criado` do CutFlow.
- `update_user`: cria ou troca a linha `UserBinding` de id = `id_of(u)`. `name` ou `password` no corpo:
  400 `Nome, usuário e senha são alterados no módulo Usuários do CutFlow.`
- `create_user`: sempre esse mesmo 400 (usuário se cria no CutFlow).
- `users` de um perfil conta só vínculos de usuários que existem e não são administradores do CutFlow.

### B5 Importação (`test_fiscal_ingest.py`)

```
fiscal_zip:    xmls_from_zip(bytes) -> [{"name", "xml"}]       # ApiError(400, mensagem do original)
fiscal_jobs:   MAX_QUEUED_BYTES; enqueue(job, size) (fila serial única); queued_bytes(); start(tarefa) (thread própria)
               wait_idle(timeout=30) -> bool (para testes); recover(db)
               # recover: Upload PENDENTE/PROCESSANDO -> ERRO "Interrompido: a API reiniciou durante a importação.
               # Envie de novo."; AuditRun RODANDO -> ERRO com finishedAt
fiscal_ingest: limites (20 arquivos, 50 MB por arquivo e no total, XML 5 MB, ZIP 5000 entradas / 3000 XMLs / 150 MB /
               taxa 200); roots_of(cliente) -> set; direction_of(doc, raizes) -> "entrada"|"saida"
               same_content(xml_guardado, parsed, lidos=None) -> bool
               decide(existente|None, parsed, lidos=None) -> "nova"|"mesma"|"substitui"|"recusa"|"mantem"
               ingest_xml(db, client_id, xml, upload_id=None, shared=None) -> {"outcome", "status"?, "change"?}
               failure_reason(exc) -> str; process_upload(db, upload_id, [{"name","xml"}])
               create_uploads, list_uploads, get_upload (req)
fiscal_audit:  client_context(db, client_id); audit_stored_document(db, doc_id, rules=None, ctx=None, lidos=None) -> status|None
               audit_parsed_document(db, doc, parsed, rules, ctx) -> status
               run_client_audit(db, client_id, de_ms=None, ate_ms=None) -> AuditRunDTO (409 se já há uma)
               rule_groups, supplier_groups, run_audit, get_run (req)
```

`create_uploads`, na ordem do original: mais de 20 arquivos, arquivo acima de 50 MB, soma acima de 50 MB; cliente
(`own_client`); sem `clientes.gerenciar` e sem cliente = 403; nenhum arquivo = 400; fila cheia = 503. Base64 ilegível =
400 `Dados inválidos.`. Tipo pela extensão (`.zip` ZIP, `.txt` SPED, resto XML); XML decodificado em UTF-8 com
`errors="replace"`; SPED é lido por `fiscal_sped.read_sped` e vai para `fiscal_sped.import_sped`. A resposta são as linhas criadas (UploadRowDTO).

### B6 Consultas (`test_fiscal_leituras.py`)

```
fiscal_notas:  load_note(db, note_id) -> nota carregada|None (seção 7; a B7 usa); list_notes, get_note (req)
fiscal_painel: dashboard, credits, nfse_summary (req)
fiscal_diag:   answer_question(db, cliente, pergunta) -> {"answer", "mode": "regras"}; ask (req)
```

### B7 Saídas (`test_fiscal_saidas.py`)

```
fiscal_sped:   SIT_SEM_EFEITO, MAX_STORED_DIVERGENCES = 10000; decode_sped(bytes) -> str; parse_sped(texto) -> SpedParsed
               cross_check(entries, docs_por_chave, docs_no_periodo) -> [Divergence]
               read_sped(bytes) -> SpedParsed                    # sem banco
               process_sped(db, upload_id, file_name, bytes)    # grava SpedFile, divergências e o envio; erro = exceção
               import_sped(aberta, upload_id, file_name, lido)  # idem, na fila: consulta, cruza fora da trava, grava
               list_sped, get_sped (req)
fiscal_export: EXPORT_HEADER, EXPORT_MAX_ROWS = 50000; neutralize_formula(s)
               list_for_export(db, condições, valores, max=EXPORT_MAX_ROWS) -> (achados com "document" sem xml e "item", cortado)
               export_rows(achados, regras) -> [[...]]; to_csv(rows) -> str (com BOM, ";", CRLF)
               to_xlsx(cliente, rows, truncated_at=None) -> bytes; export_report (req)
fiscal_pdf:    render_note_html(carregada, now_ms=None) -> str; note_html (req)    # o CSS do documento vai no .py
```

### Fora do backend

- Tela (F0 em diante): o build de `tools/fiscal-web` grava `fiscal.js`, `fiscal-fontes.css`, outros `fiscal*.js|css` e
  `.woff2` em `local/fiscal` (só esses saem pelo servidor; `PAGE` são os dois primeiros). A `api.py` lista a pasta ao
  carregar: arquivo novo pede reiniciar o servidor.
- B4: `ctx` do `server.py`, `usuarios.LOCAIS`, backup e restauração (seção 6), `build.ps1` (`sqlite3`, `xml`,
  `urllib.request`, `ssl`, `queue`; `zlib` é embutido no Python do Windows e fica fora; `tests/test_instalador.py`
  confere a lista contra os imports do módulo) e a linha do `local/fiscal` no CI.
- Integração: `test_fiscal_gate.py` (o módulo pelo `server.py`: acesso e arquivos servidos), `test_fiscal_pacote.py`
  (o `.cfmod`, que não leva testes nem o `contrato.json`) e `tests/fiscal_check.js` (a tela contra o servidor real).

### Apoio de teste (`tests/fiscal_apoio.py`)

`from fiscal_apoio import FiscalTest, api, fiscal_db, cnpj, AGORA` (com `tests/` no `sys.path`). `FiscalTest` dá
dados temporários por teste e: `db`, `ctx_maquina()`, `usuario(login, admin=, chao=)`, `vincular(login, role,
permissions)`, `analista(perms)`, `ctx_de(login)`, `chamar(método, caminho, q, b, ctx)`, `erro(status, ...)`,
`novo_cliente(**colunas)`, `nova_nota(client_id, items, findings, **colunas)`. Teste que dispara tarefa em segundo plano
espera `fiscal_jobs.wait_idle()` antes de terminar.

## 9. Testes originais e onde cada um é portado

`fb` = `test_fiscal_base.py` (feito). N/A = não se aplica.

| Original (`apps/api/test`) | Casos | Destino |
|---|---|---|
| `admin.test.ts` | 403 do analista nas rotas de apagar | `fb` (matriz) e `test_fiscal_cadastro.py` |
| | sem token 401 | N/A: a sessão é do CutFlow (`tests/test_server_login.py`; `fb` ServidorTests) |
| | nota de outro escritório; apagar nota, cliente, tudo; resumo | `test_fiscal_cadastro.py` (outro escritório vira id inexistente) |
| `clients.test.ts` | importação detecta o cliente | `test_fiscal_ingest.py` |
| | cadastro de clientes | `test_fiscal_cadastro.py` |
| `credits.test.ts` | créditos; lista por CFOP e modelo | `test_fiscal_leituras.py` (a permissão Créditos também em `fb`) |
| `engine.test.ts` | parser | `test_fiscal_xml.py` |
| | motor, veredito, datas da Reforma, regra por NCM | `test_fiscal_regras.py` |
| `hardening.test.ts` | 6.1 nota autorizada não é sobrescrita | `test_fiscal_ingest.py` |
| | 6.2 rotação de sessão; 6.4 bloqueio de login; senha provisória | N/A: JWT, cookies e senha são do original; o login é o do CutFlow |
| | 6.3 dados reduzidos por perfil e avisos | `test_fiscal_cadastro.py` |
| `ingest.test.ts` | motivo das falhas; leituras por lote e por arquivo | `test_fiscal_ingest.py` |
| `migrations.test.ts` | banco novo, rodar de novo, cópia antes, arquivo que não é banco, migração que falha | `fb` (SubidaTests) |
| | baseline.prisma, banco do `db push`, perda de dados, `db:nova` | N/A: ferramentas do Prisma; o banco do módulo nasce vazio |
| `money.test.ts` | centavos | `fb` (ArredondamentoTests); a soma em BigInt vira int do Python |
| `nfse.test.ts` | leitura | `test_fiscal_xml.py` |
| | regras e faixa do ISS | `test_fiscal_regras.py` |
| `pipeline.test.ts` | envio; auditoria em segundo plano; achados por regra | `test_fiscal_ingest.py` |
| | leituras, painel, ordenação e páginas | `test_fiscal_leituras.py` |
| | CSV e XLSX; SPED x notas | `test_fiscal_saidas.py` |
| | cache de regras | `test_fiscal_regras.py` (sem cache: N/A, e a edição aparece na hora) |
| | avisos lidos por usuário | `test_fiscal_cadastro.py` |
| `security.test.ts` | forja de JWT; login e sessão; CF-Connecting-IP; cabeçalhos e CORS | N/A: são do `server.py` do CutFlow, testados no núcleo |
| | permissões; perfil corrompido; corpo acima de 1 MB | `fb` |
| | id alheio 404; duas auditorias | `test_fiscal_ingest.py` |
| | parâmetros, datas e páginas inválidos | `fb` (FiltrosTests), `test_fiscal_leituras.py`, `test_fiscal_saidas.py` |
| | teto da exportação; CSV e HTML sem injeção | `test_fiscal_saidas.py` |
| | XML e ZIP maliciosos | `test_fiscal_xml.py` (DOCTYPE) e `test_fiscal_ingest.py` (ZIP) |
| `sped.test.ts` | leitura e cruzamento | `test_fiscal_saidas.py` |
| `team.test.ts` | quem cria e altera | `fb` (matriz) e `test_fiscal_cadastro.py` |
| | criar com senha, primeiro acesso, redefinir senha, outro escritório | N/A (senha e usuários no CutFlow); portar o 400 de `create_user` |
| | não rebaixar a si mesmo, promover, perfis | `test_fiscal_cadastro.py` |
| `units.test.ts` | CT-e | `test_fiscal_xml.py` |
| | present.ts (trecho e mensagem ao fornecedor) | `test_fiscal_regras.py` |
| | direção da nota | `test_fiscal_ingest.py` |

`helpers/sped.ts` e `helpers/zip.ts` viram auxiliares nos testes de saídas e importação. Os testes da tela
(`apps/web/test`, `packages/shared/test`) ficam com a tela compilada (integração).

## 10. Diferenças decididas em relação ao original

1. Erro de validação sai só com a mensagem (sem `issues`).
2. Limite de pedidos por usuário, não por IP.
3. Datas só em ISO e no fuso fixo -03:00 (sem horário de verão antes de 2019).
4. O nome do produto "Nay Fiscal" vira "CutFlow Fiscal" em tudo o que aparece (textos das regras, tela, PDF e XLSX);
   o resto dos textos é idêntico ao original.
5. Analista sem perfil não vê nem a lista de clientes (no original só ocorreria mexendo no banco).
6. Computador principal e administrador do CutFlow respondem como OWNER.
7. "Apagar tudo" encerra com erro os envios que não terminaram, inclusive os sem cliente (no original, o envio
   automático em andamento traria as notas de volta). Limpar um cliente é como no original.
8. O PDF usa as cores e o logotipo do CutFlow.
9. O XLSX sai sem o campo de autor (creator).
10. Linhas com a mesma data (exportações e SPED) saem na ordem de gravação (`rowid`); no original o empate não tem ordem
    garantida.
