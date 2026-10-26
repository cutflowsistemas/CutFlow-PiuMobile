"""Indicadores: painel só de leitura sobre planejamentos, encaixes, exportações e (se houver) a produção.

GET /api/local/indicadores/painel/<de>/<ate>[/<material>/<cliente>] — datas YYYY-MM-DD; material e
cliente vêm com encodeURIComponent, "-" = todos. Não grava nada.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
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
EXPORT_PAGES = 20        # 20 × 100 = EXPORTS_MAX do store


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


def _exports(de: date) -> list:
    out = []
    for page in range(EXPORT_PAGES):
        try:
            got = store.read_history(page * 100, 100, "exports")["items"]
        except (OSError, ValueError):   # registro ilegível: o cartão mostra 0, o resto do painel segue
            break
        out.extend(got)
        last = got[-1].get("t") if got and isinstance(got[-1], dict) else None
        if len(got) < 100 or (isinstance(last, str) and last[:10] < de.isoformat()):
            break
    return out


def _producao():
    """Lê sem _read_safe: ele grava ao recuperar o .bak, e este módulo não escreve no arquivo de outro."""
    p = store.data_dir() / "producao.json"
    try:
        if not p.is_file() or p.stat().st_size > PROD_MAX_BYTES:
            return None
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return _com_arquivo(doc) if isinstance(doc, dict) else None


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
    if method != "GET" or parts[0] != "painel" or len(parts) not in (3, 5):
        raise ApiError(404, "Caminho de indicadores desconhecido.")
    de, ate = _date(parts[1]), _date(parts[2])
    if ate < de:
        raise ApiError(400, "Período invertido.")
    if (ate - de).days >= RANGE_MAX:
        raise ApiError(400, "Período maior que %d dias." % RANGE_MAX)
    mat, cli = (_filter(parts[3]), _filter(parts[4])) if len(parts) == 5 else ("", "")
    try:
        doc = store.load()
    except ValueError:
        raise ApiError(503, "Dados do núcleo ilegíveis.")
    return painel(doc, _plan_doc, _exports(de), _producao(), de, ate, mat, cli)
