"""Indicadores: painel só de leitura sobre planejamentos, encaixes, exportações e (se houver) a produção.

GET /api/local/indicadores/painel/<de>/<ate>[/<material>/<cliente>[/<v>]] — datas YYYY-MM-DD; material e
cliente vêm com encodeURIComponent, "-" = todos. Não grava nada.
A resposta traz "v" (versão: arquivos, filtros e minuto). Pedido com o v atual recebe só {"v", "igual": true}.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from datetime import date, datetime
from urllib.parse import unquote

import store

from indicadores_calc import painel

STATIC = ("indicadores.js", "indicadores.css")
PAGE = ("indicadores.css", "indicadores.js")
# Sem REV_FILE: o painel não tem arquivo próprio; a tela se atualiza sozinha a cada 5 s.

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RANGE_MAX = 400          # dias por consulta
FILTER_MAX = 200         # caracteres de material/cliente
PROD_MAX_BYTES = 64 * 1024 * 1024
V_RE = re.compile(r"^[0-9a-f]{20}$")
PAINEL_MAX = 32          # filtros diferentes guardados ao mesmo tempo
_agora = datetime.now    # os testes trocam


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def _date(s: str) -> date:
    if not DATE_RE.match(s):
        raise ApiError(400, "Data inválida.")
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise ApiError(400, "Data inválida.")


def _filter(seg: str) -> str:
    if len(seg) > FILTER_MAX * 12:
        raise ApiError(400, "Filtro longo demais.")
    try:
        s = unquote(seg, errors="strict") if seg != "-" else ""
    except UnicodeDecodeError:
        raise ApiError(400, "Filtro inválido.")
    if len(s) > FILTER_MAX or any(unicodedata.category(c)[0] == "C" for c in s):
        raise ApiError(400, "Filtro inválido.")
    return s


def _plan_doc(pid: str) -> dict:
    try:
        return store.load_project(pid, "plan")
    except Exception:   # id ruim ou arquivo corrompido: o planejamento fica sem aproveitamento
        return {}


def _sig(p):
    try:
        st = p.stat()
        return [st.st_mtime_ns, st.st_size]
    except OSError:
        return None


_EXP: dict = {"key": None, "itens": []}


def _exports() -> list:
    """Registros de exportação (até EXPORTS_MAX), relidos só quando o exports.jsonl muda."""
    p = store.data_dir() / "exports.jsonl"
    key = (str(p), _sig(p))
    if _EXP["key"] != key:
        try:
            with store.LOCK:
                linhas = store._log_lines(p)[-store.EXPORTS_MAX:]
        except (OSError, ValueError):   # registro ilegível: o cartão mostra 0, o resto do painel segue
            linhas = []
        itens = []
        for ln in linhas:
            try:
                itens.append(json.loads(ln))
            except ValueError:
                continue
        _EXP.update(key=key, itens=itens)
    return _EXP["itens"]


_PROD: dict = {"key": None, "doc": None}


def _producao():
    """Lê sem _read_safe: ele grava ao recuperar o .bak, e este módulo não escreve no arquivo de outro.
    Reparseado só quando o producao.json muda."""
    p = store.data_dir() / "producao.json"
    try:
        st = p.stat()
    except OSError:
        return None
    if st.st_size > PROD_MAX_BYTES:
        return None
    key = (str(p), st.st_mtime_ns, st.st_size)
    if _PROD["key"] != key:
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = None
        _PROD.update(key=key, doc=doc if isinstance(doc, dict) else None)
    return _com_arquivo(_PROD["doc"]) if _PROD["doc"] is not None else None


def _versao(de: date, ate: date, mat: str, cli: str, agora: datetime) -> str:
    """Muda quando muda qualquer arquivo que o painel lê, o filtro ou o minuto (a coluna "Há" conta o relógio)."""
    d = store.data_dir()
    planos = [0, 0]
    try:
        for e in os.scandir(d):
            if e.name.startswith("plan_") and e.name.endswith(".json"):
                planos = [planos[0] + 1, max(planos[1], e.stat().st_mtime_ns)]
    except OSError:
        pass
    raw = json.dumps([str(d), [_sig(d / n) for n in ("store.json", "producao.json", "producao-arquivo.json", "exports.jsonl")],
                      planos, de.isoformat(), ate.isoformat(), mat, cli, agora.strftime("%Y-%m-%dT%H:%M")])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


_PAINEL: dict = {}   # versão -> painel; as abas abertas dividem o mesmo cálculo


_ARQ: dict = {"key": None, "doc": {}}


def _com_arquivo(doc: dict) -> dict:
    """Junta data/producao-arquivo.json: OPs concluídas que a Produção tirou do principal (producao/api.py
    _arquivar). O principal vence quando um id está nos dois. Cópia em custos/api.py (contrato entre módulos);
    acima de PROD_MAX_BYTES o arquivo fica de fora (só o histórico antigo some do painel)."""
    p = store.data_dir() / "producao-arquivo.json"
    try:
        st = p.stat()
        if st.st_size > PROD_MAX_BYTES:
            return doc
        key = (str(p), st.st_mtime_ns, st.st_size)
        if _ARQ["key"] != key:   # o painel relê a cada 5 s; o arquivo muda pouco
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


def handle(method: str, rest: str, body: dict, ctx: dict) -> dict:
    parts = rest.split("/")
    if method != "GET" or parts[0] != "painel" or len(parts) not in (3, 5, 6):
        raise ApiError(404, "Caminho de indicadores desconhecido.")
    de, ate = _date(parts[1]), _date(parts[2])
    if ate < de:
        raise ApiError(400, "Período invertido.")
    if (ate - de).days >= RANGE_MAX:
        raise ApiError(400, "Período maior que %d dias." % RANGE_MAX)
    mat, cli = (_filter(parts[3]), _filter(parts[4])) if len(parts) >= 5 else ("", "")
    if len(parts) == 6 and not V_RE.match(parts[5]):
        raise ApiError(400, "Versão inválida.")
    agora = _agora()
    v = _versao(de, ate, mat, cli, agora)
    if len(parts) == 6 and parts[5] == v:
        return {"v": v, "igual": True}
    if v not in _PAINEL:
        try:
            doc = store.load()
        except ValueError:
            raise ApiError(503, "Dados do núcleo ilegíveis.")
        if len(_PAINEL) >= PAINEL_MAX:
            _PAINEL.clear()
        _PAINEL[v] = painel(doc, _plan_doc, _exports(), _producao(), de, ate, mat, cli, agora)
    return dict(_PAINEL[v], v=v)
