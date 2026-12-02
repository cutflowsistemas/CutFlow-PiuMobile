"""Banco do módulo Fiscal (data/fiscal.db, SQLite em WAL), erro da API e o que as consultas das várias áreas dividem.

Uma conexão por pedido ou por tarefa (open_db() e close()); a conexão não passa de uma thread para outra.
Fora de tx() cada comando grava sozinho; mais de um comando que precise valer junto vai dentro de `with tx(db):`.
Tabelas e colunas têm os nomes do schema do app original. Datas em milissegundos, dinheiro em centavos.
"""
from __future__ import annotations

import importlib
import itertools
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import store

import fiscal_num

DB_FILE = "fiscal.db"
REV_FILE = "fiscal_rev.json"
LOG = logging.getLogger("nest.server")   # o mesmo registro do servidor (data/logs/server.log)

INVALID = "Dados inválidos."
NOT_FOUND = "Registro não encontrado."
GENERIC = "Algo deu errado no servidor. Tente de novo."
BAD_DATE = "Data inválida. Use AAAA-MM-DD."
BAD_DB = "Não foi possível ler ou copiar o banco fiscal.db. Nada foi alterado."
NEWER_DB = "O banco do módulo Fiscal é de uma versão mais nova do Piu Core. Atualize o programa."

# chamadas uma vez por banco, na primeira abertura, quando o módulo existe
HOOKS = (("fiscal_jobs", "recover"), ("fiscal_rules", "sync"))


class ApiError(Exception):
    """Erro com resposta pronta: o servidor manda a mensagem com esse status."""

    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def invalid() -> ApiError:
    return ApiError(400, INVALID)


def not_found() -> ApiError:
    return ApiError(404, NOT_FOUND)


# ---------- esquema ----------

_AGORA = "(CAST((julianday('now') - 2440587.5) * 86400000 AS INTEGER))"
_ID = "id TEXT NOT NULL PRIMARY KEY"
_CRIADO = "createdAt INTEGER NOT NULL DEFAULT " + _AGORA


def _fk(coluna: str, tabela: str, obrigatoria=True, apaga="CASCADE") -> str:
    return "%s TEXT %sREFERENCES %s(id) ON DELETE %s ON UPDATE CASCADE" % (
        coluna, "NOT NULL " if obrigatoria else "", tabela, apaga)


def _textos(*nomes) -> list:
    return ["%s TEXT NOT NULL DEFAULT ''" % n for n in nomes]


def _zeros(*nomes) -> list:
    """Inteiros que começam em 0: contadores e dinheiro em centavos."""
    return ["%s INTEGER NOT NULL DEFAULT 0" % n for n in nomes]


def _bool(nome: str, padrao: int) -> str:
    return "%s INTEGER NOT NULL DEFAULT %d CHECK (%s IN (0, 1))" % (nome, padrao, nome)


def _tabela(nome: str, *colunas) -> str:
    partes = [c for item in colunas for c in (item if isinstance(item, list) else [item])]
    return "CREATE TABLE %s (%s);" % (nome, ", ".join(partes))


def _indice(tabela: str, *colunas) -> str:
    return "CREATE INDEX %s_%s_idx ON %s (%s);" % (tabela, "_".join(colunas), tabela, ", ".join(colunas))


# O schema.prisma do original sem Office (há um só escritório: este Piu Core), RefreshToken e LoginAttempt (o login é o
# do Piu Core); User virou UserBinding, o vínculo de um login do Piu Core com um papel e um perfil.
_SCHEMA_V1 = "\n".join((
    _tabela("Profile", _ID, "name TEXT NOT NULL", "permissions TEXT NOT NULL DEFAULT '[]'"),
    _tabela("UserBinding", _ID, "login TEXT NOT NULL", _textos("criado"), "role TEXT NOT NULL DEFAULT 'ANALISTA'",
            _bool("active", 1), _fk("profileId", "Profile", False, "SET NULL"), _CRIADO),
    # toda chave estrangeira tem índice: sem ele, cada linha apagada no pai varre a tabela filha (com o store.LOCK preso)
    _indice("UserBinding", "profileId"),
    _tabela("DocumentEvent", _ID, "clientId TEXT NOT NULL", "key TEXT NOT NULL", "number TEXT NOT NULL",
            "type TEXT NOT NULL", "userId TEXT", _textos("userName"), "uploadId TEXT", _CRIADO),
    _indice("DocumentEvent", "createdAt"), _indice("DocumentEvent", "clientId", "key"),
    _tabela("Client", _ID, "name TEXT NOT NULL", "tradeName TEXT", "cnpj TEXT NOT NULL UNIQUE",
            "regime TEXT NOT NULL DEFAULT 'LUCRO_REAL'", "city TEXT", "cityCode TEXT", "uf TEXT", "cnae TEXT", _CRIADO),
    _tabela("Establishment", _ID, _fk("clientId", "Client"), "label TEXT NOT NULL", "cnpj TEXT NOT NULL",
            _bool("isMatriz", 0)),
    _indice("Establishment", "clientId"),
    _tabela("Upload", _ID, "userId TEXT", _fk("clientId", "Client", False), "fileName TEXT NOT NULL",
            "skipped INTEGER NOT NULL DEFAULT 0", "createdClients TEXT NOT NULL DEFAULT '[]'", "kind TEXT NOT NULL",
            "status TEXT NOT NULL DEFAULT 'PROCESSANDO'", _zeros("total", "processed", "okCount", "errorCount"),
            "message TEXT", _CRIADO),
    _indice("Upload", "createdAt"), _indice("Upload", "clientId"),
    _tabela("Document", _ID, _fk("clientId", "Client"), _fk("uploadId", "Upload", False, "SET NULL"),
            "model TEXT NOT NULL", "key TEXT NOT NULL", "number TEXT NOT NULL", "series TEXT NOT NULL",
            "direction TEXT NOT NULL", "issuedAt INTEGER NOT NULL", _textos("natOp"), "emitterCnpj TEXT NOT NULL",
            "emitterName TEXT NOT NULL", _textos("emitterCity", "emitterCityCode", "emitterUf"), "emitterCrt TEXT",
            _textos("recipientCnpj", "recipientName", "recipientCity", "recipientCityCode", "recipientUf",
                    "emitterStreet", "emitterNumber", "emitterComplement", "emitterDistrict", "emitterCep", "emitterIe",
                    "recipientStreet", "recipientNumber", "recipientComplement", "recipientDistrict", "recipientCep",
                    "recipientIe"),
            "exitAt INTEGER", "protocolAt INTEGER", "modFrete TEXT", _textos("additionalInfo"), "nfse TEXT",
            _zeros(*fiscal_num.DOC_MONEY), "cStat TEXT", "protocol TEXT", _bool("cancelled", 0),
            "status TEXT NOT NULL DEFAULT 'pendente'", _textos("verdict"), "auditedAt INTEGER", "xml TEXT NOT NULL",
            _CRIADO, "UNIQUE (clientId, key)"),
    _indice("Document", "clientId", "issuedAt"), _indice("Document", "clientId", "direction", "verdict"),
    _indice("Document", "clientId", "status"), _indice("Document", "key"), _indice("Document", "uploadId"),
    _tabela("DocumentItem", _ID, _fk("documentId", "Document"), "n INTEGER NOT NULL",
            _textos("code", "description", "ncm", "cfop", "unit"), "qty REAL NOT NULL DEFAULT 0",
            "unitValue REAL NOT NULL DEFAULT 0", _zeros("total"), "icmsTable TEXT", "cstIcms TEXT",
            _zeros("vIcms"), "cstPis TEXT", _zeros("vPis"), "cstCofins TEXT", _zeros("vCofins"),
            _bool("hasIbsCbs", 0), "cstIbsCbs TEXT", "cClassTrib TEXT", "pIbs REAL NOT NULL DEFAULT 0",
            _zeros("vIbs"), "pCbs REAL NOT NULL DEFAULT 0", _zeros("vCbs")),
    _indice("DocumentItem", "documentId"),
    _tabela("Rule", _ID, "code TEXT NOT NULL UNIQUE", "field TEXT NOT NULL", "title TEXT NOT NULL",
            "kind TEXT NOT NULL DEFAULT 'tributaria'", "mode TEXT NOT NULL",
            "state TEXT NOT NULL DEFAULT 'interpretada'", "severity TEXT NOT NULL DEFAULT 'erro'",
            "definition TEXT NOT NULL DEFAULT '{}'", "description TEXT NOT NULL", "what TEXT NOT NULL",
            "why TEXT NOT NULL", "how TEXT NOT NULL", "fixTag TEXT", "legalBasis TEXT NOT NULL", "source TEXT",
            "action TEXT NOT NULL DEFAULT 'conferir'", _bool("active", 1), "version INTEGER NOT NULL DEFAULT 1"),
    _tabela("Finding", _ID, _fk("documentId", "Document"), _fk("itemId", "DocumentItem", False),
            "ruleCode TEXT NOT NULL", "field TEXT NOT NULL", "kind TEXT NOT NULL", "severity TEXT NOT NULL",
            "observed TEXT NOT NULL", "expected TEXT NOT NULL", _CRIADO),
    _indice("Finding", "documentId", "severity"), _indice("Finding", "ruleCode", "severity"),
    _indice("Finding", "itemId"),
    _tabela("AuditRun", _ID, _fk("clientId", "Client"), "status TEXT NOT NULL DEFAULT 'RODANDO'",
            _zeros("total", "processed"), "startedAt INTEGER NOT NULL DEFAULT " + _AGORA, "finishedAt INTEGER"),
    _indice("AuditRun", "clientId", "status"),
    _tabela("Notification", _ID, "userId TEXT", "type TEXT NOT NULL", "title TEXT NOT NULL", "message TEXT NOT NULL",
            "link TEXT", "severity TEXT NOT NULL DEFAULT 'INFO'", "readAt INTEGER", _CRIADO),
    _indice("Notification", "createdAt"),
    _tabela("NotificationRead", _fk("notificationId", "Notification"), "userId TEXT NOT NULL",
            "readAt INTEGER NOT NULL DEFAULT " + _AGORA, "PRIMARY KEY (notificationId, userId)"),
    _tabela("SpedFile", _ID, _fk("clientId", "Client"), "fileName TEXT NOT NULL", "cnpj TEXT NOT NULL",
            "periodStart INTEGER NOT NULL", "periodEnd INTEGER NOT NULL", "entries INTEGER NOT NULL",
            _zeros("ignored", "divergenceCount"), _CRIADO),
    _indice("SpedFile", "clientId", "createdAt"),
    _tabela("SpedDivergence", _ID, _fk("spedFileId", "SpedFile"), "kind TEXT NOT NULL", "key TEXT NOT NULL",
            "number TEXT NOT NULL", "documentId TEXT", "sped TEXT NOT NULL", "xml TEXT NOT NULL"),
    _indice("SpedDivergence", "spedFileId", "kind"),
))

# um script por versão, aplicado em ordem; nunca editar um já publicado, só acrescentar
MIGRATIONS = (_SCHEMA_V1,)


# ---------- abertura ----------

_BOOT = threading.RLock()
_PRONTOS: dict = {}   # caminho do banco -> identidade do arquivo já preparado


def db_path() -> Path:
    return store.data_dir() / DB_FILE


def connect(path: Path) -> sqlite3.Connection:
    """Conexão crua (sem preparar o banco). Use open_db()."""
    db = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")   # o que se apaga é sobrescrito com zeros, não fica nas páginas livres
        db.execute("PRAGMA journal_mode=WAL")   # quem lê não espera quem grava
    except BaseException:
        db.close()
        raise
    return db


def _migrar(db: sqlite3.Connection, path: Path) -> None:
    versao = db.execute("PRAGMA user_version").fetchone()[0]
    if versao > len(MIGRATIONS):
        raise ApiError(500, NEWER_DB)
    if 0 < versao < len(MIGRATIONS):
        copia = sqlite3.connect(str(path.with_name("%s.v%d.bak" % (path.stem, versao))))
        try:
            db.backup(copia)
        finally:
            copia.close()
    for n in range(versao, len(MIGRATIONS)):
        try:
            db.executescript("BEGIN IMMEDIATE;\n%s\nPRAGMA user_version=%d;\nCOMMIT;" % (MIGRATIONS[n], n + 1))
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise


def _rodar_ganchos(db: sqlite3.Connection) -> None:
    for modulo, funcao in HOOKS:
        try:
            mod = importlib.import_module(modulo)
        except ModuleNotFoundError as exc:
            if exc.name != modulo:
                raise
            continue
        getattr(mod, funcao)(db)


def forget() -> None:
    """Esquece os bancos já preparados: a próxima abertura confere a versão e roda HOOKS de novo."""
    with _BOOT:
        _PRONTOS.clear()


def open_db() -> sqlite3.Connection:
    """Conexão pronta. Na primeira abertura de cada banco: cria ou atualiza o esquema e roda HOOKS, com os outros
    pedidos esperando. Nada fica aberto depois que quem chamou fecha (a restauração de backup troca o arquivo)."""
    path = db_path()
    chave = str(path.resolve())
    with _BOOT:
        db = None
        try:
            db = connect(path)
            st = os.stat(path)
            identidade = (st.st_dev, st.st_ino)   # arquivo trocado (backup restaurado) = prepara de novo
            if _PRONTOS.get(chave) == identidade:
                return db
            _migrar(db, path)
        except sqlite3.Error:
            if db is not None:
                db.close()
            LOG.exception("fiscal: banco ilegível ou migração falhou")
            raise ApiError(500, BAD_DB) from None
        except BaseException:
            if db is not None:
                db.close()
            raise
        _PRONTOS[chave] = identidade   # antes dos ganchos: eles podem abrir outra conexão
        try:
            _rodar_ganchos(db)
        except BaseException:
            _PRONTOS.pop(chave, None)
            db.close()
            raise
        return db


# ---------- gravação ----------

_ESCRITA = threading.RLock()   # um escritor por vez no processo: ninguém desiste esperando o SQLite
_SAVEPOINTS = itertools.count()
_NOME_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")
_ID_LOCK = threading.Lock()
_ultimo = [0]
_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


@contextmanager
def tx(db: sqlite3.Connection):
    """Transação de escrita: grava tudo ou nada. Pode ser aninhada (vira SAVEPOINT)."""
    if db.in_transaction:
        nome = "fx%d" % next(_SAVEPOINTS)
        db.execute("SAVEPOINT " + nome)
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK TO " + nome)
            db.execute("RELEASE " + nome)
            raise
        db.execute("RELEASE " + nome)
        return
    with _ESCRITA:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise


ESPERA_COMPACTAR_MS = 2000   # quanto a compactação espera quem ainda lê o banco


def compact(db: sqlite3.Connection) -> None:
    """Depois de apagar em massa: devolve o espaço ao disco (VACUUM) e esvazia o -wal, onde ficaria o conteúdo antigo.
    Chamar fora de transação e com o store.LOCK (a api já segura), que impede a restauração e as tarefas no meio. O
    arquivo continua o mesmo. Se não der (banco em uso, disco cheio) o que foi apagado continua apagado: só fica o
    aviso no registro."""
    espera = db.execute("PRAGMA busy_timeout").fetchone()[0]
    with _ESCRITA:
        try:
            db.execute("PRAGMA busy_timeout=%d" % ESPERA_COMPACTAR_MS)
            db.execute("VACUUM")
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                LOG.warning("fiscal: banco em uso, o -wal não foi esvaziado")
        except sqlite3.Error:
            LOG.warning("fiscal: não foi possível compactar o banco", exc_info=True)
        finally:
            db.execute("PRAGMA busy_timeout=%d" % espera)


def now_ms() -> int:
    return int(time.time() * 1000)


def _b36(n: int, largura: int) -> str:
    out = ""
    for _ in range(largura):
        n, r = divmod(n, 36)
        out = _B36[r] + out
    return out


def new_id() -> str:
    """Identificador opaco que cresce com a ordem de criação (o desempate por id do original conta com isso)."""
    with _ID_LOCK:
        _ultimo[0] = max(int(time.time() * 1000) * 1000, _ultimo[0] + 1)
        n = _ultimo[0]
    return "c" + _b36(n, 12) + _b36(secrets.randbits(62), 12)


def _nome(n: str) -> str:
    if not _NOME_RE.fullmatch(n):
        raise ValueError("Nome de tabela ou coluna inválido: %r" % n)
    return '"%s"' % n


def insert(db: sqlite3.Connection, table: str, values: dict):
    """INSERT; cria o "id" se não veio e o devolve (NotificationRead não tem id: devolve None)."""
    row = dict(values)
    if table != "NotificationRead" and "id" not in row:
        row["id"] = new_id()
    db.execute("INSERT INTO %s (%s) VALUES (%s)" % (
        _nome(table), ", ".join(map(_nome, row)), ", ".join("?" * len(row))), list(row.values()))
    return row.get("id")


def update(db: sqlite3.Connection, table: str, row_id: str, values: dict) -> int:
    """UPDATE pela chave "id"; devolve quantas linhas mudaram."""
    alvo = _nome(table)
    campos = ", ".join("%s = ?" % _nome(k) for k in values)
    if not values:
        return 0
    return db.execute("UPDATE %s SET %s WHERE id = ?" % (alvo, campos), [*values.values(), row_id]).rowcount


def one(db: sqlite3.Connection, sql: str, args=()):
    """Primeira linha como dict, ou None."""
    r = db.execute(sql, args).fetchone()
    return None if r is None else dict(r)


def rows(db: sqlite3.Connection, sql: str, args=()) -> list:
    return [dict(r) for r in db.execute(sql, args).fetchall()]


# ---------- revisão (as outras abas se atualizam quando ela muda) ----------

_REV_LOCK = threading.Lock()


def read_rev() -> int:
    try:
        rev = json.loads((store.data_dir() / REV_FILE).read_text(encoding="utf-8")).get("rev")
    except (OSError, ValueError, AttributeError):
        return 0
    return rev if isinstance(rev, int) and not isinstance(rev, bool) else 0


def bump_rev() -> None:
    """Depois de gravar (a api.py chama nas rotas que gravam; tarefa em segundo plano chama ao terminar)."""
    with _REV_LOCK:
        try:
            store.atomic_write(store.data_dir() / REV_FILE, json.dumps({"rev": read_rev() + 1}))
        except OSError:
            LOG.exception("fiscal: não gravou a revisão")   # a operação já valeu; só o aviso às abas se perde


# ---------- consultas: parâmetros e regras divididas entre as áreas (lib/query.ts e services/filters.ts) ----------

SEV_ORDER = {"erro": 0, "atencao": 1, "a_verificar": 2, "ok": 3}
_DIA_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ALIAS_RE = re.compile(r"([A-Za-z]+\.)?")


def scope_query(q: dict) -> dict:
    """ScopeQuery: clientId, from, to e direction, só os que vieram; qualquer valor fora do formato é 400."""
    out = {}
    for k in ("clientId", "from", "to", "direction"):
        if k not in q:
            continue
        v = q[k]
        if not isinstance(v, str):
            raise invalid()
        if k == "clientId":
            ok = len(v) <= 100
        elif k == "direction":
            ok = v in ("entrada", "saida", "all")
        else:
            ok = v == "" or _DIA_RE.fullmatch(v) is not None
        if not ok:
            raise invalid()
        out[k] = v
    return out


def _dia(v, hora: str):
    if v is None or v == "":
        return None
    ms = fiscal_num.parse_date("%sT%s-03:00" % (v, hora)) if isinstance(v, str) and _DIA_RE.fullmatch(v) else None
    if ms is None:
        raise ApiError(400, BAD_DATE)
    return ms


def period(q: dict) -> tuple:
    """(de, até) em ms a partir de "from" e "to": 00:00:00 e 23:59:59 de Brasília; None = sem limite."""
    return _dia(q.get("from"), "00:00:00"), _dia(q.get("to"), "23:59:59")


def scope_sql(q: dict, alias: str = "") -> tuple:
    """(condições, valores) de período e direção sobre Document; o clientId fica com quem chama."""
    if not _ALIAS_RE.fullmatch(alias):
        raise ValueError("Apelido de tabela inválido.")
    de, ate = period(q)
    sql, args = [], []
    for valor, cond in ((de, "issuedAt >= ?"), (ate, "issuedAt <= ?")):
        if valor is not None:
            sql.append(alias + cond)
            args.append(valor)
    if q.get("direction") in ("entrada", "saida"):
        sql.append(alias + "direction = ?")
        args.append(q["direction"])
    return sql, args


def int_query(q: dict, name: str, default: int, lo: int, hi: int) -> int:
    """z.coerce.number().int().min(lo).max(hi).default(default)."""
    if name not in q:
        return default
    v = q[name]
    n = fiscal_num.to_number(v) if isinstance(v, str) else fiscal_num.NAN
    if not (lo <= n <= hi and n == int(n)):
        raise invalid()
    return int(n)


def enum_query(q: dict, name: str, values, default=None):
    """Opção de uma lista fechada; ausente = default."""
    if name not in q:
        return default
    if not isinstance(q[name], str) or q[name] not in values:
        raise invalid()
    return q[name]


def safe_json(text, fallback):
    """JSON guardado no banco: ilegível ou vazio vira o fallback, sem derrubar o pedido."""
    if not isinstance(text, str) or not text:
        return fallback
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return fallback


def counterpart(d) -> dict:
    """A outra parte da nota: na entrada o emitente; na saída o destinatário."""
    p = "emitter" if d["direction"] == "entrada" else "recipient"
    return {"name": d[p + "Name"], "cnpj": d[p + "Cnpj"]}


def service_summary(text):
    """Resumo de serviço para a linha da lista (só NFS-e), a partir da coluna Document.nfse."""
    n = safe_json(text, None)
    if not isinstance(n, dict) or not n:
        return None
    return {"code": n.get("serviceCode"), "description": n.get("description"), "issRate": n.get("issRate"),
            "issValue": n.get("issValue"), "retained": n.get("issRetention") in ("2", "3"),
            "competence": n.get("competence")}


def action_label(direction: str, action: str, severity: str) -> str:
    """Rótulo da ação por achado: na entrada quem corrige é o fornecedor."""
    if severity != "erro":
        return "Conferir"
    if direction == "entrada":
        return "Pedir correção ao fornecedor"
    return "Cancelar e reemitir" if action == "cancelar_reemitir" else "Conferir"
