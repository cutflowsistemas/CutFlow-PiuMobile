# Padrão para módulos independentes (`local/<nome>/`)

Vale para todo módulo **novo**. Os cinco módulos atuais (Produção, Demandas, Custos, Indicadores e Fiscal) não
precisam ser adaptados e podem fazer algumas coisas de outro jeito. Testes, metas e relatório final seguem
[QUALIDADE.md](QUALIDADE.md).

Um módulo é uma pasta em `local/` com um `api.py`. Ele só liga com `NEST_LOCAL=1` (código-fonte) ou, no programa
instalado, como pacote `.cfmod` assinado que a licença libera. O núcleo funciona sem ele.

## 1. Antes de começar

Responder, e aprovar com o dono do projeto:

- Para que serve e quem usa (computador principal, usuários da rede, aparelho do chão de fábrica)?
- Que dados ele grava? Que dados do núcleo ou de outro módulo ele só lê?
- Vai para o Git ou fica só nesta máquina?
- Quem pode fazer cada operação, principalmente apagar?
- Precisa de arquivo que não seja `.json` (banco SQLite, anexos)? Ver [Backup](#4-dados).

Se tiver tela, o desenho é aprovado antes da implementação. Commit, push e pull request só quando pedidos.

## 2. Nome e arquivos

**Nome:** letras minúsculas e números, começando por letra, de 2 a 20 caracteres (`[a-z][a-z0-9]{1,19}`). Não usar:

- tela ou dado do núcleo: `produtos`, `planejamento`, `encaixe`, `export`, `presets`, `sistema`, `usuarios`,
  `pecas`, `plan`, `prod`, `store`, `exports`, `history`, `rede`, `sessoes`, `backup`, `avisos`;
- módulo que já existe;
- `pendentes`, `removidos` e nomes reservados do Windows (`con`, `nul`, `com1`…).

**Arquivos:** todos direto na pasta, sem subpastas.

| Arquivo | Conteúdo |
|---|---|
| `api.py` | Contrato com o servidor, rotas, permissões, validação e gravação |
| `<nome>_calc.py` | Cálculos puros (sem ler nem gravar arquivo), quando houver |
| `<nome>_*.py` | Outras partes do backend, quando o `api.py` crescer |
| `<nome>.js`, `<nome>.css` | Tela |
| `test_<nome>_*.py` | Testes |
| `CONTRATO.md` | Só quando o backend tem vários arquivos ou é porte de outro sistema |
| `contrato.json` | Opcional, só para os testes (fica fora do pacote) |

Todos os módulos entram no mesmo `sys.path`: dois arquivos `.py` com o mesmo nome em módulos diferentes colidem,
por isso o prefixo `<nome>_`. Nunca `import api` (todo módulo tem um).

## 3. Contrato do `api.py`

| Nome | Obrigatório | O que é |
|---|---|---|
| `handle(method, rest, body, ctx)` | sim | Atende `/api/local/<nome>/<rest>` e devolve um `dict` |
| `INFO` | sim, em módulo novo | `{"nome", "descricao", "icone"}` que o núcleo mostra |
| `STATIC` | com tela | Arquivos que o navegador pode baixar: só `.js`, `.css` e `.woff2` |
| `PAGE` | com tela | Os que a página carrega, na ordem; todos também no `STATIC` |
| `REV_FILE` | não | JSON em `data/` cujo `rev` avisa as outras abas |
| `KINDS` | não | Tipos extras de trava de edição |
| `iniciar(nucleo)` | não | Chamado quando o servidor sobe e quando o módulo é recarregado, para quem precisa trabalhar sem ninguém na tela. Devolve um observador de pedidos (chamado com método, caminho, status, ms, bytes, ip, papel, navegador e aba) ou `None` |
| `parar(final)` | com `iniciar` | Encerra o que o `iniciar` abriu: `False` quando o módulo sai ou é recarregado, `True` quando o servidor encerra |

`iniciar` não pode demorar, e nada começa no `import` (os testes carregam todos os módulos). `nucleo` só tem funções
de leitura: `bloqueios()`, `rede()`, `dwgconv()` e `backup()`; ver `local/monitoramento/CONTRATO.md`. O módulo nunca
faz `import server`: o servidor roda como `__main__` e viria uma segunda cópia, vazia.

### `INFO`

| Campo | Regra | Sem ele |
|---|---|---|
| `nome` | 1 a 40 caracteres | aparece o nome da pasta |
| `descricao` | 1 a 80 caracteres | "Módulo local" |
| `icone` | `i-` seguido de 1 a 40 letras minúsculas, números ou traço; é o `id` de um `<symbol>` criado pelo JS do módulo | `i-box` |

Texto só com caracteres imprimíveis (as pontas são aparadas). O servidor descarta o campo inválido sem avisar:
conferir a tela Usuários. O `INFO` alimenta a tela Usuários e as abas de quem só tem acesso a módulos; o botão do
menu e o título da tela são do próprio módulo.

### `handle`

- `method` é `GET` ou `POST` (os outros não chegam). Operação que altera dados é sempre `POST`.
- `rest` é o caminho depois de `/api/local/<nome>/` (`""` na raiz), **sem** decodificar: usar `urllib.parse.unquote`.
  A consulta (`?a=1`) não chega; parâmetro vai no caminho ou no corpo.
- `body` é sempre um `dict` (vazio no `GET`). O conteúdo não é conferido pelo servidor: validar tudo.
- Erro: levantar uma exceção com atributo `status` (400 a 599); a mensagem vai para a tela. Qualquer outra exceção
  vira 400.

| `ctx` | Valor |
|---|---|
| `papel` | `"maquina"` (computador principal, sem login), `"completo"` (usuário da rede) ou `"operador"` (aparelho do chão) |
| `usuario`, `nome` | Login e nome da sessão; `None` sem sessão |
| `admin` | `True` só para usuário administrador. **No computador principal é `False`**: quem libera é o `papel` |
| `pessoa` | Pessoa das Demandas ligada ao login, ou `None` |
| `tab` | Identificação da aba (`X-Tab`) |
| `lease_owner(chave, tab)` | Quem está com a trava `(tipo, id)`, se não for esta aba |

**Permissão é decidida no servidor, pelo `ctx`, nunca por algo que veio no corpo.** O servidor já barra quem não
tem o módulo liberado; o que cada um pode fazer dentro dele é com o módulo. Esconder um botão não protege nada.

## 4. Dados

- Um arquivo `data/<nome>.json` (extras: `data/<nome>-<parte>.json`), sempre por `store.data_dir()`; gravar com
  `store.atomic_write` e ler com `store._read_safe`.
- O arquivo tem `rev` (sobe a cada gravação) e cada registro tem `_rv` (a revisão em que mudou). Quem altera manda
  o `rev` que está vendo; se o registro mudou depois, responder **409**. O `_rv` nunca vem do cliente.
- **Arquivo ilegível ou em formato inesperado nunca é tratado como vazio**, senão a próxima gravação apaga o que
  havia: responder 503 e não gravar.
- Ler, alterar e gravar com `store.LOCK` segurada: é a trava que a restauração de backup usa. (Custos e Produção
  usam trava própria; não copiar.) Trabalho demorado ou chamada de rede fica fora da trava.
- Todo texto, lista e arquivo tem limite de tamanho; todo número tem faixa e recusa `NaN`, infinito e booleano.
- Dados do núcleo ou de outro módulo: **só leitura**, direto do arquivo, sem `store._read_safe` (ele pode gravar ao
  recuperar o `.bak`). Arquivo ausente ou estragado não pode derrubar o módulo.

**Backup:** só os `.json` e `.jsonl` soltos em `data/` entram sozinhos. Banco SQLite, anexos e subpastas **ficam de
fora** até o `backup.py` ser alterado e testado (como foi feito para os anexos das Demandas e o `fiscal.db`). Decidir
isso antes de escrever o módulo.

## 5. Tela

- JavaScript puro, sem compilação, tudo dentro de uma função `(function(){…})()`: os scripts dividem o escopo global
  do `app.js`, e um nome repetido derruba o módulo. React compilado só com decisão explícita (como no Fiscal).
- Ao carregar, o script monta, uma vez só: o `<symbol id="i-<nome>">`, o botão
  `<button class="nav" data-view="<nome>" data-local="<nome>">` e a
  `<section class="board modulo-tela" id="<nome>board">`. **Sem a classe `modulo-tela`, quem só tem acesso a módulos
  vê a tela vazia.**
- Registra `window.NestLocal.views.<nome> = {open, rev, refresh}`. `refresh` é chamado quando o `rev` do `REV_FILE`
  muda; sem `REV_FILE`, `rev` devolve `null`, e o módulo cuida da própria atualização e para ao fechar a tela.
  Com `KINDS`, informar também `hold()` (o `{kind, id}` em edição) e `held(resposta)`.
- `refresh` não apaga o que a pessoa está digitando.
- Falar com o servidor por `api(caminho, corpo)`; avisos por `toast()`; confirmação de ação destrutiva por `ask()`.
- Dado vindo do servidor entra na tela por `textContent` (ou `createElement`), nunca por `innerHTML`.
- Prever os estados carregando, vazio e erro.

## 6. Visual

- Cores, espaços, cantos e fontes pelas variáveis do `index.html` (`--tx`, `--mu`, `--sf`, `--ln`, `--ac`, `--on`,
  `--ok`, `--warn`, `--bad`, `--s1`…`--s5`, `--r3`, `--t-*`), para funcionar em todos os temas.
- Todo seletor preso à tela do módulo (`#<nome>board …` ou `main[data-view="<nome>"] …`); classes com prefixo
  `<nome>-`.
- Nunca `display` com `!important` para mostrar a tela, nem `display` em regra `[data-papel]`.
- Conferir no computador e no celular, no tema padrão e no claro, e pelo teclado.
- Nada carregado da internet (a política de segurança da página bloqueia): fontes e ícones vão na pasta.

## 7. Segurança e programa instalado

- Só a biblioteca padrão do Python, e **só o que vai no programa instalado**: o que o servidor já importa mais a
  lista `$stdlib` do `installer/build.ps1`. Outra importação funciona no código-fonte e falha no instalado; exige
  acrescentar à lista e gerar um instalador novo.
- Pacote `.cfmod`: até 200 arquivos, 5 MB cada, 20 MB no total, só `.py`, `.js`, `.css`, `.json` e `.woff2`, nomes
  sem pontos além da extensão. Testes e `contrato.json` não entram.
- Nenhuma senha, chave ou dado real na pasta. Caminho de arquivo nunca é montado com texto do cliente sem validar.
- Assinatura e licença do pacote seguem o processo do emissor.

## 8. Testes mínimos

| O quê | Onde |
|---|---|
| Cálculos, incluindo limites, arredondamento e entradas ruins | `test_<nome>_calc.py` |
| Rotas: validação, limites dos dois lados, 409, arquivo danificado, permissões | `test_<nome>_api.py` (num módulo pequeno, junto do gate) |
| Pelo servidor real: desligado sem `NEST_LOCAL=1`, só o `STATIC` sai, rede sem sessão = 401, usuário sem o módulo = 403 e com ele = 200 | `test_<nome>_gate.py` |
| Fluxo crítico da tela | `tests/<nome>_check.js` (jsdom), incluído na lista `checks` do `qa.py` |

Sempre com `NEST_DATA` temporário, nunca com dados reais.

## 9. Onde registrar

| Ponto | Módulo no Git | Módulo fora do Git |
|---|---|---|
| Nome, descrição e ícone | `INFO` | `INFO` |
| Exceção `!local/<nome>/` no `.gitignore` e a lista em `test_gitignore_e_instalador` (`tests/test_local_modules.py`) | sim | não |
| Alvos de mutação: o `api.py` e os demais `.py`, com os testes de cada um | `CRITICO` no `qa.py` | `local/qa_local.json` |
| Linha de testes em `.github/workflows/test.yml` | sim | não |
| Nome na lista `MODS` de `tests/modulos_locais_check.js` | sim | não |
| Módulos citados no `README.md` e no `CLAUDE.md` | sim | não |
| Lint | o `qa.py` já cobre | `py -3 -m ruff check local/<nome>` (o `ruff check .` pula pasta ignorada) |

`qa.py unit`, `cover` e a conferência de sintaxe do JS acham sozinhos qualquer `local/<nome>/` com `api.py`.

Formato do `local/qa_local.json`:

```json
{"local/<nome>/api.py": [["local/<nome>/test_<nome>_gate.py"], null]}
```

**Não incluir módulo novo** em `LOCAIS` (`usuarios.py`), `U_ROT`, `U_GRP` ou `OPER_ROT` (`app.js`), nem o `id` da
tela na regra `[data-papel="limitado"]` do `index.html`: o `INFO` e a classe `modulo-tela` já resolvem. Na tela
Usuários ele aparece em "Outros módulos".

**Aparelho do chão de fábrica é exceção** e precisa ser aprovado, porque muda o núcleo: `OPERADOR_MODULOS`,
`OPERADOR_ROTAS` e `OPERADOR_RE` (`server.py`); `OPER_TELAS`, `OPER_ROT` e o atalho "Chão de fábrica" (`app.js`);
a regra `[data-papel="operador"]` (`index.html`); e os testes desses pontos.

## 10. Exemplo mínimo

Módulo completo que lista, grava e apaga itens. Copie os quatro arquivos para `local/<nome>/` e troque `exemplo`
pelo nome do módulo (nos nomes de arquivo, no conteúdo e no título "Exemplo"). Para rodar:

```powershell
py -3 -m unittest discover -s local/exemplo -p "test_*.py"
```

### `local/exemplo/api.py`

```python
"""Exemplo: lista de itens. Grava só data/exemplo.json.

GET  /api/local/exemplo          -> {"rev", "itens"}
POST /api/local/exemplo/salvar   {"item": {"nome"}}  (novo)  ou  {"rev", "item": {"id", "nome"}}  (altera)
POST /api/local/exemplo/apagar   {"rev", "id"}       só o computador principal ou um administrador
"""

from __future__ import annotations

import json
import re
import secrets

import store

INFO = {"nome": "Exemplo", "descricao": "Lista de itens de exemplo", "icone": "i-exemplo"}
STATIC = ("exemplo.js", "exemplo.css")   # api.py e testes não saem
PAGE = ("exemplo.css", "exemplo.js")
REV_FILE = "exemplo.json"                # o presence avisa as outras abas quando o "rev" muda

ID_RE = re.compile(r"[A-Za-z0-9_-]{1,40}")
MAX_ITENS = 500
NOME_MAX = 120
RUIM = "Dados do exemplo ilegíveis."


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def _arquivo():
    return store.data_dir() / REV_FILE


def _carregar() -> dict:
    try:
        doc = store._read_safe(_arquivo())
    except ValueError:
        raise ApiError(503, RUIM) from None
    if doc is None:   # só quando não há arquivo nenhum
        return {"rev": 0, "itens": []}
    if not (isinstance(doc, dict) and type(doc.get("rev")) is int and isinstance(doc.get("itens"), list)
            and all(isinstance(i, dict) for i in doc["itens"])):
        raise ApiError(503, RUIM)   # nunca grave por cima do que não entendeu
    return doc


def _nome(v) -> str:
    s = v.strip() if isinstance(v, str) else ""
    if not s or len(s) > NOME_MAX or not s.isprintable():
        raise ApiError(400, "Nome inválido.")
    return s


def _achar(doc: dict, item_id, rev) -> dict:
    """O item que a tela quer mudar; 409 se ele mudou depois da revisão que ela viu."""
    if not isinstance(item_id, str) or not ID_RE.fullmatch(item_id):
        raise ApiError(400, "Item inválido.")
    item = next((i for i in doc["itens"] if i.get("id") == item_id), None)
    if item is None:
        raise ApiError(404, "Item não encontrado.")
    if type(rev) is not int or item.get("_rv", 0) > rev:
        raise ApiError(409, "Alterado em outro aparelho.")
    return item


def _salvar(doc: dict, body: dict, ctx: dict, nova: int) -> None:
    row = body.get("item")
    if not isinstance(row, dict):
        raise ApiError(400, "Item inválido.")
    nome = _nome(row.get("nome"))
    if row.get("id") is None:
        if len(doc["itens"]) >= MAX_ITENS:
            raise ApiError(400, "Limite de itens atingido.")
        doc["itens"].append({"id": "it" + secrets.token_hex(8), "nome": nome, "_rv": nova})
    else:
        _achar(doc, row["id"], body.get("rev")).update(nome=nome, _rv=nova)


def _apagar(doc: dict, body: dict, ctx: dict, nova: int) -> None:
    # quem pede vem do ctx (sessão), nunca do corpo; no computador principal não há sessão: vale o papel
    if ctx.get("papel") != "maquina" and ctx.get("admin") is not True:
        raise ApiError(403, "Só o administrador apaga itens.")
    doc["itens"].remove(_achar(doc, body.get("id"), body.get("rev")))


ESCRITAS = {"salvar": _salvar, "apagar": _apagar}


def handle(method: str, rest: str, body: dict, ctx: dict) -> dict:
    with store.LOCK:   # a mesma trava da restauração de backup: nada é lido ou gravado no meio dela
        if method == "GET" and rest == "":
            return _carregar()
        escrita = ESCRITAS.get(rest) if method == "POST" else None
        if escrita is None:
            raise ApiError(404, "Caminho do exemplo desconhecido.")
        doc = _carregar()
        escrita(doc, body, ctx, doc["rev"] + 1)
        doc["rev"] += 1
        store.atomic_write(_arquivo(), json.dumps(doc, ensure_ascii=False))
        return doc
```

### `local/exemplo/exemplo.js`

```js
/* Tela do Exemplo. Tudo numa função: os scripts dos módulos dividem o escopo global do app.js.
   O que vem do servidor só entra por textContent. */
(function(){
  if(document.getElementById('exemploboard')) return;   // já montada
  const API = '/api/local/exemplo', SVG = 'http://www.w3.org/2000/svg';
  let doc = null, fila = Promise.resolve();

  const el = (tag, props, ...filhos) => {const e = Object.assign(document.createElement(tag), props); e.append(...filhos); return e};
  const svg = (tag, attrs) => {const e = document.createElementNS(SVG, tag); for(const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e};

  // o formulário é montado uma vez só: atualizar a lista não apaga o que está sendo digitado
  const campo = el('input', {id: 'exemploNome', maxLength: 120, autocomplete: 'off', required: true});
  const aviso = el('p', {className: 'exemplo-aviso', textContent: 'Carregando…'});
  aviso.setAttribute('role', 'status');
  const lista = el('ul', {className: 'exemplo-lista'});

  function desenhar(){
    aviso.textContent = doc.itens.length ? '' : 'Nenhum item ainda.';
    lista.replaceChildren(...doc.itens.map(item => el('li', {},
      el('span', {textContent: item.nome}),
      el('button', {type: 'button', textContent: 'Apagar', onclick: () => apagar(item)}))));
  }
  // um pedido por vez: resposta antiga não passa por cima de uma mais nova
  function pedir(caminho, corpo){
    const job = fila.then(() => api(API + caminho, corpo)).then(d => {doc = d; desenhar()});
    fila = job.catch(() => {});
    return job;
  }
  const carregar = () => pedir('').catch(e => {aviso.textContent = 'Não foi possível carregar: ' + e.message});

  async function gravar(caminho, corpo){
    try{await pedir(caminho, corpo); toast('Salvo', 'ok'); return true}
    catch(e){toast(e.message, 'bad'); if(e.status === 409) await carregar(); return false}
  }
  async function salvar(ev){
    ev.preventDefault();
    const nome = campo.value;
    if(await gravar('/salvar', {item: {nome}}) && campo.value === nome) campo.value = '';
  }
  async function apagar(item){
    const rev = doc.rev;   // a revisão que a pessoa está vendo ao pedir
    if(await ask('Apagar “' + item.nome + '”?', 'Apagar', true)) await gravar('/apagar', {rev, id: item.id});
  }

  const main = document.querySelector('main');
  const aberta = () => main.dataset.view === 'exemplo';

  const icone = svg('symbol', {id: 'i-exemplo', viewBox: '0 0 24 24'});
  icone.append(svg('path', {d: 'M5 7h14M5 12h14M5 17h9'}));
  document.querySelector('svg symbol').parentNode.append(icone);

  const botao = el('button', {type: 'button', className: 'nav'});
  botao.dataset.view = botao.dataset.local = 'exemplo';
  botao.dataset.tip = 'Exemplo';
  botao.setAttribute('aria-label', 'Exemplo');
  const ic = svg('svg', {class: 'ic', 'aria-hidden': 'true'});
  ic.append(svg('use', {href: '#i-exemplo'}));
  botao.append(ic, el('span', {textContent: 'Exemplo'}));
  document.querySelector('.nav[data-view="presets"]').before(botao);

  // a classe modulo-tela deixa a tela visível para quem só tem acesso a módulos
  const secao = el('section', {className: 'board modulo-tela', id: 'exemploboard'},
    el('div', {className: 'exemplo'},
      el('h2', {textContent: 'Exemplo'}),
      el('form', {className: 'exemplo-form', onsubmit: salvar},
        el('label', {className: 'f'}, 'Nome do item', campo),
        el('button', {type: 'submit', className: 'pri', textContent: 'Adicionar'})),
      aviso, lista));
  secao.setAttribute('aria-label', 'Exemplo');
  document.getElementById('planboard').before(secao);

  window.NestLocal.views.exemplo = {
    open: carregar,
    rev: () => doc ? doc.rev : null,
    refresh: () => aberta() ? carregar() : undefined,   // o presence chama quando o rev do arquivo muda
  };
  if(aberta()) carregar();
})();
```

### `local/exemplo/exemplo.css`

```css
/* Tela do Exemplo: tudo preso à tela dele; cores, espaços e fontes pelos tokens do index.html (valem em todo tema). */
main[data-view="exemplo"]{grid-template-columns:minmax(0,1fr)}
main[data-view="exemplo"] #exemploboard{display:flex}
main[data-view="exemplo"] .viewbar,main[data-view="exemplo"] .runbar,main[data-view="exemplo"] #stage,main[data-view="exemplo"] .panel{display:none}
#exemploboard{overflow:auto;min-width:0}
#exemploboard .exemplo{display:flex;flex-direction:column;gap:var(--s4);width:100%;max-width:720px;margin:0 auto;min-width:0}
#exemploboard h2{margin:0;font-size:var(--t-2xl);font-weight:650}
#exemploboard .exemplo-form{display:flex;flex-wrap:wrap;align-items:flex-end;gap:var(--s2)}
#exemploboard .exemplo-form .f{flex:1 1 220px;min-width:0}
#exemploboard .exemplo-aviso{margin:0;color:var(--mu)}
#exemploboard .exemplo-aviso:empty{display:none}
#exemploboard .exemplo-lista{display:flex;flex-direction:column;gap:var(--s2);margin:0;padding:0;list-style:none}
#exemploboard .exemplo-lista li{display:flex;align-items:center;justify-content:space-between;gap:var(--s3);padding:var(--s3);background:var(--sf);border:1px solid var(--ln);border-radius:var(--r3)}
#exemploboard .exemplo-lista span{min-width:0;overflow-wrap:anywhere}
```

### `local/exemplo/test_exemplo_gate.py`

```python
"""Exemplo pelo servidor de verdade: só liga com NEST_LOCAL=1, entrega só o STATIC, confere quem pede e protege o
arquivo. Os dados vão para uma pasta temporária (NEST_DATA), nunca para os reais.
"""

import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-exemplo-"))
import server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

API = "/api/local/exemplo"


class ExemploGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_DATA")}
        self.data = Path(tempfile.mkdtemp(prefix="nest-exemplo-data-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        server.NET_ON = False
        server.SESSIONS.clear()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        server.NET_ON = False
        server.SESSIONS.clear()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            h = {"Host": "127.0.0.1:%d" % self.port, **(headers or {})}
            c.request(method, path, body=None if body is None else json.dumps(body).encode("utf-8"), headers=h)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def post(self, rota, corpo, headers=None):
        st, raw = self.req("POST", API + "/" + rota, corpo, headers)
        return st, json.loads(raw) if st == 200 else raw.decode("utf-8")

    def novo(self, nome="Parafuso"):
        st, doc = self.post("salvar", {"item": {"nome": nome}})
        self.assertEqual(st, 200, doc)
        return doc

    def rede(self, login, modulos, admin=False):
        """Cabeçalhos de um aparelho da rede com a sessão desse usuário aberta."""
        server.NET_ON = True
        server.usuarios.criar({"login": login, "senha": "senha-teste-123", "modulos": modulos, "admin": admin},
                              server.usuarios.modulos_conhecidos(["exemplo"]))
        server.SESSIONS[server._token_hash("tok-" + login)] = {"exp": time.time() + 60, "usuario": login}
        return {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3",
                "Cookie": server.COOKIE + "=tok-" + login}

    def test_fechado_sem_env(self):
        os.environ.pop("NEST_LOCAL")
        self.assertNotIn("exemplo", [m["name"] for m in json.loads(self.req("GET", "/api/modules")[1])["local"]])
        self.assertEqual(self.req("GET", "/local/exemplo/exemplo.js")[0], 404)
        self.assertEqual(self.req("GET", API)[0], 404)

    def test_pagina_e_so_o_static(self):
        mods = json.loads(self.req("GET", "/api/modules")[1])["local"]
        meu = next(m for m in mods if m["name"] == "exemplo")
        self.assertEqual(meu["page"], ["/local/exemplo/exemplo.css", "/local/exemplo/exemplo.js"])
        self.assertEqual(meu["info"], {"nome": "Exemplo", "descricao": "Lista de itens de exemplo", "icone": "i-exemplo"})
        self.assertEqual(self.req("GET", "/local/exemplo/exemplo.js")[0], 200)
        for fora in ("api.py", "test_exemplo_gate.py", "../exemplo/api.py"):
            self.assertEqual(self.req("GET", "/local/exemplo/" + fora)[0], 404, fora)

    def test_rede_exige_sessao_e_o_modulo(self):
        server.NET_ON = True
        anonimo = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
        self.assertEqual(self.req("GET", API, headers=anonimo)[0], 401)
        self.assertEqual(self.req("GET", API, headers=self.rede("sem", ["produtos"]))[0], 403)
        self.assertEqual(self.req("GET", API, headers=self.rede("com", ["exemplo"]))[0], 200)

    def test_grava_lista_e_altera(self):
        self.assertEqual(json.loads(self.req("GET", API)[1]), {"rev": 0, "itens": []})
        doc = self.novo("  Parafuso  ")
        item = doc["itens"][0]
        self.assertEqual((doc["rev"], item["nome"], item["_rv"]), (1, "Parafuso", 1))
        st, doc = self.post("salvar", {"rev": 1, "item": {"id": item["id"], "nome": "Porca"}})
        self.assertEqual((st, doc["rev"], doc["itens"][0]["nome"]), (200, 2, "Porca"))
        self.assertEqual(json.loads(self.req("GET", API)[1]), doc)
        self.assertEqual(json.loads((self.data / "exemplo.json").read_text(encoding="utf-8")), doc)

    def test_conflito_e_item_desconhecido(self):
        item = self.novo()["itens"][0]
        self.assertEqual(self.post("salvar", {"rev": 1, "item": {"id": item["id"], "nome": "B"}})[0], 200)
        for rev in (1, None, True, "2"):
            self.assertEqual(self.post("salvar", {"rev": rev, "item": {"id": item["id"], "nome": "C"}})[0], 409, rev)
            self.assertEqual(self.post("apagar", {"rev": rev, "id": item["id"]})[0], 409, rev)
        self.assertEqual(self.post("apagar", {"rev": 2, "id": "naoexiste"})[0], 404)
        self.assertEqual(self.post("apagar", {"rev": 2, "id": "../x"})[0], 400)
        self.assertEqual(json.loads(self.req("GET", API)[1])["itens"][0]["nome"], "B")

    def test_entradas_invalidas(self):
        for nome in ("", "   ", "a" * 121, "a\nb", 7, None):
            self.assertEqual(self.post("salvar", {"item": {"nome": nome}})[0], 400, repr(nome))
        for corpo in ({}, {"item": "x"}):
            self.assertEqual(self.post("salvar", corpo)[0], 400, corpo)
        self.assertEqual(len(self.novo("a" * 120)["itens"]), 1)
        self.assertEqual(self.post("outra", {})[0], 404)
        self.assertEqual(self.req("GET", API + "/salvar")[0], 404)

    def test_limite_de_itens(self):
        itens = [{"id": "i%d" % n, "nome": "x", "_rv": 1} for n in range(499)]
        (self.data / "exemplo.json").write_text(json.dumps({"rev": 1, "itens": itens}), encoding="utf-8")
        self.assertEqual(len(self.novo()["itens"]), 500)
        self.assertEqual(self.post("salvar", {"item": {"nome": "demais"}})[0], 400)

    def test_apagar_so_o_computador_principal_ou_administrador(self):
        a, b = [i["id"] for i in (self.novo("a"), self.novo("b"))[1]["itens"]]
        comum = self.rede("comum", ["exemplo"])
        self.assertEqual(self.post("apagar", {"rev": 2, "id": a, "admin": True, "papel": "maquina"}, comum)[0], 403)
        self.assertEqual(self.post("apagar", {"rev": 2, "id": a}, self.rede("chefe", [], admin=True))[0], 200)
        server.NET_ON = False
        st, doc = self.post("apagar", {"rev": 3, "id": b})
        self.assertEqual((st, doc["itens"]), (200, []))

    def test_arquivo_danificado_nao_e_sobrescrito(self):
        arq = self.data / "exemplo.json"
        for ruim in ("{quebrado", "[1]", '{"rev": 1, "itens": [7]}', '{"itens": []}'):
            arq.write_text(ruim, encoding="utf-8")
            self.assertEqual(self.req("GET", API)[0], 503, ruim)
            self.assertEqual(self.post("salvar", {"item": {"nome": "novo"}})[0], 503, ruim)
            self.assertEqual(arq.read_text(encoding="utf-8"), ruim)


if __name__ == "__main__":
    unittest.main()
```

## 11. Conferência final

Copie para o relatório da tarefa e marque cada item.

- [ ] Perguntas da seção 1 respondidas e tela aprovada antes de implementar.
- [ ] Nome válido; arquivos soltos na pasta, com o prefixo do módulo.
- [ ] `INFO` completo e conferido na tela Usuários.
- [ ] `STATIC` só com o que o navegador precisa; `PAGE` dentro dele.
- [ ] Entradas validadas com limites; permissões decididas pelo `ctx`.
- [ ] Gravação atômica sob `store.LOCK`, com `rev`/`_rv`, 409 e proteção de arquivo ilegível.
- [ ] Backup decidido e testado, se houver algo além de `.json` solto.
- [ ] Tela com `modulo-tela`, sem `innerHTML` com dados, com estados carregando, vazio e erro.
- [ ] Conferida como usuário que só tem o módulo, no celular, no tema claro e pelo teclado.
- [ ] Só bibliotecas que vão no programa instalado.
- [ ] Registrado nos pontos da seção 9.
- [ ] `py -3 qa.py all` e `py -3 qa.py mutate` executados; relatório de 10 itens do `QUALIDADE.md`.
