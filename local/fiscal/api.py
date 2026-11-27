"""Fiscal: conferência de NF-e, NFC-e, CT-e e NFS-e (porte em Python do backend do nay-fiscal). Contrato: CONTRATO.md.

A tela sempre manda POST /api/local/fiscal/<caminho original sem /api> com {"m": método, "q": consulta, "b": corpo} e
recebe {"data": ...}; GET /api/local/fiscal devolve {"rev": n}. Cada rota aponta para "módulo:função", importado só
quando pedido.

Todo pedido que abre o fiscal.db faz isso com store.LOCK segurado: a restauração de backup troca o arquivo com a mesma
trava, então nenhum pedido lê, cria ou grava no meio dela. Só a rota de rede (`network`) roda fora da trava.
"""
from __future__ import annotations

import importlib
import json
import math
import re
import threading
import time
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote

import store

import fiscal_db
import fiscal_num
import fiscal_perm
from fiscal_db import ApiError

HERE = Path(__file__).resolve().parent
_STATIC_RE = re.compile(r"fiscal[A-Za-z0-9_-]{0,54}\.(js|css)|[A-Za-z0-9_-]{1,60}\.woff2")


def _static_files(folder: Path) -> tuple:
    """O que a tela pode baixar: fiscal*.js, fiscal*.css e fontes .woff2 da própria pasta."""
    try:
        return tuple(sorted(f.name for f in folder.iterdir() if _STATIC_RE.fullmatch(f.name) and f.is_file()))
    except OSError:
        return ()


STATIC = _static_files(HERE)
PAGE = ("fiscal-fontes.css", "fiscal.js")
REV_FILE = fiscal_db.REV_FILE

NOT_ROUTE = "Não encontrado."
NOT_READY = "Função ainda não disponível."
TOO_LARGE = "Request body is too large"   # texto do original (Fastify)
LONG_PARAM = "'/api/%s' is exceeding the max param length"   # idem
MAX_JSON = 1024 * 1024   # corpo das rotas que não são envio de arquivo
MAX_PARAM = 100
METHODS = ("GET", "POST", "PATCH", "PUT", "DELETE")
GLOBAL_RATE = (600, 60)   # pedidos por janela em segundos, somando as rotas sem limite próprio


class Route(NamedTuple):
    method: str
    path: str                  # caminho do original sem "/api/"; ":nome" é parâmetro
    perms: tuple               # todas exigidas
    handler: str               # "módulo:função", fn(req) -> dados
    rate: tuple | None = None  # (máximo, segundos); None = divide o GLOBAL_RATE
    admin: bool = False        # além das permissões, não ser ANALISTA
    open: bool = False         # responde a quem não tem vínculo
    upload: bool = False       # corpo sem o limite de 1 MB
    writes: bool = False       # sobe a rev quando dá certo
    network: bool = False      # consulta de fora, sem banco: roda sem store.LOCK e recebe db=None


def _route(method, path, handler, *perms, **kw) -> Route:
    kw.setdefault("writes", method != "GET")
    return Route(method, path, perms, handler, **kw)


ROUTES = (
    _route("GET", "health", "api:health"),
    _route("GET", "me", "api:me", open=True),
    _route("GET", "notifications", "fiscal_avisos:list_notifications"),
    _route("POST", "notifications/read", "fiscal_avisos:mark_read"),
    _route("POST", "ia/ask", "fiscal_diag:ask", "ia", rate=(30, 60), writes=False),
    _route("GET", "credits", "fiscal_painel:credits", "creditos"),
    _route("GET", "dashboard", "fiscal_painel:dashboard", "inicio"),
    _route("GET", "nfse/summary", "fiscal_painel:nfse_summary", "nfse"),
    _route("GET", "notes", "fiscal_notas:list_notes", "notas"),
    _route("GET", "notes/:id", "fiscal_notas:get_note", "notas"),
    _route("GET", "notes/:id/pdf.html", "fiscal_pdf:note_html", "notas"),
    _route("DELETE", "notes/:id", "fiscal_wipe:delete_note", "dados.apagar"),
    _route("GET", "audit/rules", "fiscal_audit:rule_groups", "auditoria"),
    _route("GET", "audit/suppliers", "fiscal_audit:supplier_groups", "auditoria"),
    _route("POST", "audit/run", "fiscal_audit:run_audit", "auditoria", "auditoria.rodar"),
    _route("GET", "audit/runs/:id", "fiscal_audit:get_run", "auditoria"),
    _route("GET", "audit/export", "fiscal_export:export_report", "auditoria"),
    _route("POST", "uploads", "fiscal_ingest:create_uploads", "importar", rate=(30, 60), upload=True),
    _route("GET", "uploads", "fiscal_ingest:list_uploads", "importar"),
    _route("GET", "uploads/:id", "fiscal_ingest:get_upload", "importar"),
    _route("GET", "sped", "fiscal_sped:list_sped", "auditoria"),
    _route("GET", "sped/:id", "fiscal_sped:get_sped", "auditoria"),
    _route("GET", "cnpj/:cnpj", "fiscal_cnpj:lookup_route", "clientes.gerenciar", rate=(20, 60), network=True),
    _route("GET", "clients", "fiscal_clientes:list_clients"),
    _route("POST", "clients", "fiscal_clientes:create_client", "clientes.gerenciar"),
    _route("PATCH", "clients/:id", "fiscal_clientes:update_client", "clientes.gerenciar"),
    _route("DELETE", "clients/:id", "fiscal_clientes:delete_client", "dados.apagar"),
    _route("DELETE", "clients/:id/documents", "fiscal_wipe:wipe_client", "dados.apagar"),
    _route("DELETE", "data/documents", "fiscal_wipe:wipe_all", "dados.apagar"),
    _route("GET", "admin/summary", "fiscal_wipe:summary", "dados.apagar"),
    _route("GET", "admin/users", "fiscal_team:list_users", "gestao"),
    _route("POST", "admin/users", "fiscal_team:create_user", "gestao", admin=True),
    _route("PATCH", "admin/users/:id", "fiscal_team:update_user", "gestao", admin=True),
    _route("GET", "admin/profiles", "fiscal_team:list_profiles", "gestao"),
    _route("POST", "admin/profiles", "fiscal_team:create_profile", "gestao", admin=True),
    _route("PUT", "admin/profiles/:id", "fiscal_team:update_profile", "gestao", admin=True),
    _route("DELETE", "admin/profiles/:id", "fiscal_team:delete_profile", "gestao", admin=True),
)


class Request(NamedTuple):
    db: object      # sqlite3.Connection deste pedido (a api fecha); None na rota de rede
    me: dict        # UserDTO de quem pede
    params: dict    # ":id" e afins, já decodificados
    q: dict         # consulta: textos, como numa URL
    b: object       # corpo (dict, ou None)


def health(_req) -> dict:
    return {"ok": True}


def me(req) -> dict:
    return req.me


def _match(method: str, rest: str):
    """(rota, parâmetros) ou (None, None). Os caminhos fixos não se confundem com os de parâmetro na tabela."""
    partes = rest.split("/")
    for r in ROUTES:
        modelo = r.path.split("/")
        if r.method != method or len(modelo) != len(partes):
            continue
        params = {}
        for m, p in zip(modelo, partes):
            if m.startswith(":") and p:
                params[m[1:]] = unquote(p)
            elif m != p:
                break
        else:
            return r, params
    return None, None


def _resolve(spec: str):
    """A função da rota. Módulo ou função que ainda não existe = 501; import quebrado dentro dele sobe como erro."""
    modulo, nome = spec.split(":")
    if modulo == "api":
        return globals()[nome]
    try:
        mod = importlib.import_module(modulo)
    except ModuleNotFoundError as exc:
        if exc.name != modulo:
            raise
        raise ApiError(501, NOT_READY) from None
    fn = getattr(mod, nome, None)
    if fn is None:
        raise ApiError(501, NOT_READY)
    return fn


# ---------- limite de pedidos (@fastify/rate-limit: janela fixa), por usuário no lugar do IP ----------

_clock = time.monotonic
_HITS: dict = {}   # (balde, quem) -> [pedidos, fim da janela]
_HITS_LOCK = threading.Lock()


def reset_rate_limits() -> None:
    with _HITS_LOCK:
        _HITS.clear()


def _rate_check(key: tuple, rate: tuple) -> None:
    maximo, janela = rate
    with _HITS_LOCK:
        agora = _clock()
        if len(_HITS) > 1000:
            for k in [k for k, v in _HITS.items() if v[1] <= agora]:
                del _HITS[k]
        v = _HITS.get(key)
        if v is None or v[1] <= agora:
            v = _HITS[key] = [0, agora + janela]
        v[0] += 1
        if v[0] <= maximo:
            return
        falta = math.ceil(v[1] - agora)
    n, unidade = (round(falta / 60), "minute") if falta >= 60 else (falta, "second")
    raise ApiError(429, "Rate limit exceeded, retry in %d %s%s" % (n, unidade, "" if n == 1 else "s"))


def _size(b) -> int:
    return len(json.dumps(b, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"))


# ---------- entrada ----------

def handle(method: str, rest: str, body: dict, ctx: dict) -> dict:
    """/api/local/fiscal/<rest>. Erro previsto: ApiError(status, mensagem). O resto vai para o registro e vira 500."""
    try:
        return _handle(method, rest, body, ctx)
    except ApiError:
        raise
    except Exception:
        fiscal_db.LOG.exception("fiscal: erro em %s %r", method, rest[:200])
        raise ApiError(500, fiscal_db.GENERIC) from None


def _handle(method, rest, body, ctx) -> dict:
    if ctx.get("papel") not in ("maquina", "completo"):
        raise ApiError(403, fiscal_perm.FORBIDDEN)
    if method == "GET" and rest == "":
        with store.LOCK:
            db = fiscal_db.open_db()
            try:
                if not fiscal_perm.load_me(db, ctx)[1]:
                    raise ApiError(403, fiscal_perm.FORBIDDEN)
            finally:
                db.close()
            return {"rev": fiscal_db.read_rev()}
    if method != "POST" or not rest:
        raise ApiError(404, NOT_ROUTE)
    if not isinstance(body, dict):
        raise fiscal_db.invalid()
    m, q, b = body.get("m"), body.get("q"), body.get("b")
    q = {} if q is None else q
    if not isinstance(m, str) or m not in METHODS or not isinstance(q, dict):
        raise fiscal_db.invalid()
    route, params = _match(m, rest)
    if route is None:
        raise ApiError(404, NOT_ROUTE)
    if any(len(v) > MAX_PARAM for v in params.values()):   # no original é o roteador que recusa, antes de tudo
        raise ApiError(414, LONG_PARAM % rest)
    quem = ctx.get("usuario") or ctx.get("papel")
    _rate_check((route.handler if route.rate else "*", quem), route.rate or GLOBAL_RATE)
    if not route.upload and b is not None and _size(b) > MAX_JSON:
        raise ApiError(413, TOO_LARGE)
    with store.LOCK:
        db = fiscal_db.open_db()
        try:
            eu, vinculado = fiscal_perm.load_me(db, ctx)
            if not (vinculado or route.open):
                raise ApiError(403, fiscal_perm.FORBIDDEN)
            fiscal_perm.require(eu, route.perms, route.admin)
            if not route.network:
                data = _resolve(route.handler)(Request(db, eu, params, q, b))
        finally:
            db.close()   # desfaz o que ficou sem COMMIT
        if route.writes:
            fiscal_db.bump_rev()
    if route.network:
        data = _resolve(route.handler)(Request(None, eu, params, q, b))
    return {"data": fiscal_num.json_safe(data)}
