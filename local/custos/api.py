"""Custos: preço de chapa por material × espessura, custo-hora por etapa e custo de cada planejamento.

Grava só data/custos.json. Lê (nunca grava) store.json, plan_<id>.json e, se existir, data/producao.json.
"""

from __future__ import annotations

import json
import math
import re
import secrets
import threading
import time
from pathlib import Path

import store

from custos_calc import calcular

LOCK = threading.Lock()
ENTITIES = ("precos", "horas", "config")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
PLAN_RE = store.ID_RE
MAX_PRECOS = 500
MAX_HORAS = 100
VALOR_MAX = 1e9
TAXA_MAX = 1e7


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def _path() -> Path:
    return store.data_dir() / "custos.json"


def _empty() -> dict:
    return {"rev": 0, "precos": [], "horas": [], "config": {"id": "config", "refugoPct": 0, "_rv": 0}}


def _load() -> dict:
    found = store._read_safe(_path())
    if not isinstance(found, dict):
        return _empty()
    base = _empty()
    for k in ("precos", "horas"):
        if isinstance(found.get(k), list):
            base[k] = [r for r in found[k] if isinstance(r, dict)]
    if isinstance(found.get("config"), dict):
        base["config"] = found["config"]
    if isinstance(found.get("rev"), int) and not isinstance(found.get("rev"), bool):
        base["rev"] = found["rev"]
    return base


def _write(doc: dict) -> None:
    store.atomic_write(_path(), json.dumps(doc, ensure_ascii=False))


def _num(v, name: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ApiError(400, name + " inválido.")
    return float(v)


def _text(v, name: str, limit: int, empty: bool = False) -> str:
    if not isinstance(v, str) or any(ord(c) < 32 for c in v):
        raise ApiError(400, name + " inválido.")
    s = v.strip()
    if not empty and not s:
        raise ApiError(400, name + " vazio.")
    if len(s) > limit:
        raise ApiError(400, name + " longo demais.")
    return s


def _id(v, name: str = "id") -> str:
    if not isinstance(v, str) or not ID_RE.match(v):
        raise ApiError(400, name + " inválido.")
    return v


def _live(rows: list) -> list:
    return [r for r in rows if not r.get("deletedAt")]


def _target(doc: dict, entity, rid):
    if entity == "config":
        return doc["config"]
    if entity not in ENTITIES or not isinstance(rid, str):
        return None
    return next((r for r in doc[entity] if r.get("id") == rid), None)   # inclui apagadas: também é conflito


def _check_rev(doc: dict, body: dict, target) -> None:
    rev = body.get("rev")
    if rev == doc["rev"] and isinstance(rev, int) and not isinstance(rev, bool):
        return
    # Rev velha só recusa se a própria linha mudou depois dela; linha sem _rv conta como 0.
    if not isinstance(rev, int) or isinstance(rev, bool) or (target is not None and (target.get("_rv") or 0) > rev):
        raise ApiError(409, "Alterado em outro aparelho.")


# Rev que a gravação em curso vai receber; só muda sob LOCK. O _rv vem sempre daqui, nunca do cliente.
_RV = [0]


def _stamp(row: dict) -> dict:
    row["updatedAt"] = int(time.time() * 1000)
    row["_rv"] = _RV[0]
    return row


def _save_preco(doc: dict, row: dict) -> dict:
    rid = row.get("id")
    rid = _id(rid) if rid else "pr" + secrets.token_hex(8)
    key = _text(row.get("key"), "Material", 120)
    if any(r.get("key") == key and r.get("id") != rid for r in _live(doc["precos"])):
        raise ApiError(400, "Já existe preço para " + key + ".")
    modo = row.get("modo")
    if modo not in ("chapa", "m2"):
        raise ApiError(400, "Modo do preço inválido.")
    return {"id": rid, "key": key, "modo": modo, "valor": _num(row.get("valor"), "Preço", 0, VALOR_MAX)}


def _save_hora(doc: dict, row: dict) -> dict:
    return {"id": _id(row.get("id"), "Etapa"), "valor": _num(row.get("valor"), "Custo-hora", 0, TAXA_MAX)}


def _upsert(doc: dict, entity: str, row: dict) -> None:
    if entity == "config":
        doc["config"] = _stamp({"id": "config", "refugoPct": _num(row.get("refugoPct"), "Refugo aproveitável", 0, 100)})
        return
    built = _stamp((_save_preco if entity == "precos" else _save_hora)(doc, row))
    rows = doc[entity]
    for i, old in enumerate(rows):
        if old.get("id") == built["id"]:
            rows[i] = built
            return
    if len(_live(rows)) >= (MAX_PRECOS if entity == "precos" else MAX_HORAS):
        raise ApiError(400, "Limite de linhas atingido.")
    rows.append(built)


def _producao():
    """data/producao.json do módulo Produção, só leitura. Ausente ou ilegível: None (o custo segue sem tempo real).
    Lido direto, sem store._read_safe: aquele promove o .bak e gravaria no arquivo de outro módulo."""
    p = store.data_dir() / "producao.json"
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return _com_arquivo(doc) if isinstance(doc, dict) else None


_ARQ: dict = {"key": None, "doc": {}}


def _com_arquivo(doc: dict) -> dict:
    """Junta data/producao-arquivo.json: OPs concluídas que a Produção tirou do principal (producao/api.py
    _arquivar). O principal vence quando um id está nos dois. Cópia em indicadores/api.py (contrato entre módulos)."""
    p = store.data_dir() / "producao-arquivo.json"
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
        if _ARQ["key"] != key:   # o arquivo muda pouco: só relê quando muda
            arq = json.loads(p.read_text(encoding="utf-8"))
            _ARQ.update(key=key, doc=arq if isinstance(arq, dict) else {})
    except (OSError, ValueError):
        return doc
    arq, out = _ARQ["doc"], dict(doc)
    lista = lambda d, k: [r for r in d.get(k) if isinstance(r, dict)] if isinstance(d.get(k), list) else []
    ids = {k: {r.get("id") for r in lista(doc, k)} for k in ("ops", "tarefas")}
    for k in ("ops", "tarefas"):
        out[k] = lista(doc, k) + [r for r in lista(arq, k) if r.get("id") not in ids[k]]
    out["eventos"] = lista(doc, "eventos") + [e for e in lista(arq, "eventos") if e.get("tarefa") not in ids["tarefas"]]
    return out


def _etapas(prod) -> list:
    out = []
    for e in (prod or {}).get("etapas") or [] if isinstance((prod or {}).get("etapas"), list) else []:
        if isinstance(e, dict) and isinstance(e.get("id"), str) and ID_RE.match(e["id"]) and not e.get("deletedAt"):
            out.append({"id": e["id"], "nome": str(e.get("nome") or e["id"])[:120]})
    return out or [{"id": "corte", "nome": "Corte"}]


def _view(doc: dict) -> dict:
    core = store.load()
    planos, keys = [], set()
    nomes = {x["id"]: str(x.get("name") or "")[:200] for x in core.get("products") or []
             if isinstance(x, dict) and isinstance(x.get("id"), str)}
    for p in core.get("plans") or []:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not PLAN_RE.match(p["id"]):
            continue
        for c in p.get("cutList") or [] if isinstance(p.get("cutList"), list) else []:
            if isinstance(c, dict) and isinstance(c.get("key"), str) and len(c["key"]) <= 120:
                keys.add(c["key"])
        planos.append({"id": p["id"], "nome": str(p.get("name") or "")[:200], "status": str(p.get("status") or "")[:40],
                       "encaixado": bool(p.get("nestAt")), "op": p["op"][:40] if isinstance(p.get("op"), str) else "",
                       "cliente": p["client"][:120] if isinstance(p.get("client"), str) else "",
                       # Nomes dos produtos, para a busca da tela; sem nome, nada (o id não diz nada ao usuário).
                       "produtos": sorted({nomes[i["id"]] for i in (p.get("items") if isinstance(p.get("items"), list) else [])[:200]
                                           if isinstance(i, dict) and nomes.get(i.get("id") if isinstance(i.get("id"), str) else "")})})
    keys |= {r.get("key") for r in _live(doc["precos"])}
    return {"rev": doc["rev"], "precos": _live(doc["precos"]), "horas": _live(doc["horas"]), "config": doc["config"],
            "planos": planos, "keys": sorted(k for k in keys if isinstance(k, str)), "etapas": _etapas(_producao())}


def _plano(doc: dict, pid: str) -> dict:
    if not PLAN_RE.match(pid):
        raise ApiError(400, "Planejamento inválido.")
    core = store.load()
    plan = next((p for p in core.get("plans") or [] if isinstance(p, dict) and p.get("id") == pid), None)
    if plan is None:
        raise ApiError(404, "Planejamento não encontrado.")
    try:
        nest_doc = store.load_project(pid, "plan")
    except ValueError:
        raise ApiError(400, "Arquivo do planejamento ilegível.")
    nomes = {p["id"]: str(p.get("name") or "")[:200] for p in core.get("products") or []
             if isinstance(p, dict) and isinstance(p.get("id"), str)}
    out = calcular(plan, nest_doc, doc, _producao(), nomes)
    out["rev"] = doc["rev"]
    return out


# Contrato com o server.py do núcleo (módulo local genérico).
STATIC = ("custos.js", "custos.css")   # api.py, custos_calc.py e testes não saem
PAGE = ("custos.css", "custos.js")
REV_FILE = "custos.json"               # _path(): o presence avisa as outras abas


def handle(method: str, rest: str, body: dict, ctx: dict) -> dict:
    """/api/local/custos/<rest>: "" (cadastros), plano/<id> (custo), upsert, delete."""
    if not isinstance(body, dict):
        raise ApiError(400, "Pedido inválido.")
    with LOCK:
        doc = _load()
        if method == "GET":
            if rest == "":
                return _view(doc)
            if rest.startswith("plano/"):
                return _plano(doc, rest[len("plano/"):])
            raise ApiError(404, "Caminho de custos desconhecido.")
        if method != "POST":
            raise ApiError(404, "Caminho de custos desconhecido.")
        entity = body.get("entity")
        if entity not in ENTITIES:
            raise ApiError(400, "Cadastro desconhecido.")
        _RV[0] = int(doc["rev"]) + 1
        if rest == "upsert":
            row = body.get("row")
            if not isinstance(row, dict):
                raise ApiError(400, "Registro inválido.")
            _check_rev(doc, body, _target(doc, entity, row.get("id")))
            _upsert(doc, entity, row)
        elif rest == "delete":
            if entity == "config":
                raise ApiError(400, "Configuração não se apaga.")
            rid = _id(body.get("id"))
            _check_rev(doc, body, _target(doc, entity, rid))
            row = next((r for r in doc[entity] if r.get("id") == rid and not r.get("deletedAt")), None)
            if row is None:
                raise ApiError(404, "Não encontrado.")
            row["deletedAt"] = _stamp(row)["updatedAt"]
        else:
            raise ApiError(404, "Caminho de custos desconhecido.")
        doc["rev"] = int(doc["rev"]) + 1
        _write(doc)
        return _view(doc)
