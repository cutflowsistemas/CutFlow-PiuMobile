"""Produção: etapas, operadores, OP a partir do planejamento, apontamento e cronoanálise. Um JSON."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time
from pathlib import Path

import store

import producao_calc as calc

LOCK = threading.Lock()
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
NN_RE = re.compile(r"^[A-Za-z0-9_.-]{1,20}$")
CODE_RE = re.compile(r"^[0-9]{4}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
POR = ("chapa", "produto")
ACOES = ("iniciar", "pausar", "retomar", "concluir")
MOTIVOS = ("setup", "falta de material", "manutenção", "intervalo", "outro")
# Tetos: o arquivo é lido inteiro a cada pedido.
MAX = {"etapas": 20, "operadores": 200, "ops": 5000, "tarefas": 20000, "eventos": 100000, "tempos": 5000}
MAX_CICLOS = 500
MAX_TAREFAS_OP = 2000
TENTATIVAS = 5
BLOQUEIO_S = 60
MAX_PECAS_CHAPA = 5000      # acima disso o tablet não desenha a chapa
MAX_PONTOS_CHAPA = 200_000
ITER = 100_000   # pbkdf2-sha256: código de 4 dígitos é fraco; o bloqueio online é a defesa principal


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def _path() -> Path:
    return store.data_dir() / "producao.json"


def _empty() -> dict:
    return {"rev": 0, "etapas": [{"id": "corte", "nome": "Corte", "ordem": 1, "por": "chapa", "_rv": 0}],
            "operadores": [], "ops": [], "tarefas": [], "eventos": [], "tempos": []}


_CACHE: dict = {"key": None, "doc": None}   # leitura dos GET: o arquivo só é reparseado quando muda


def _load(cache: bool = False) -> dict:
    """cache=True só para leitura (GET): o doc devolvido é compartilhado e não pode ser alterado."""
    key = None
    if cache:
        try:
            st = _path().stat()
            key = (str(_path()), st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        if key is not None and _CACHE["key"] == key:
            return _CACHE["doc"]
    found = store._read_safe(_path())
    if not isinstance(found, dict) or not isinstance(found.get("etapas"), list):
        return _empty()   # só grava na primeira alteração
    for k in MAX:
        if not isinstance(found.get(k), list):
            found[k] = []
    found["rev"] = found.get("rev") if isinstance(found.get("rev"), int) else 0
    if key is not None:
        _CACHE.update(key=key, doc=found)
    return found


def _write(doc: dict) -> None:
    store.atomic_write(_path(), json.dumps(doc, ensure_ascii=False))


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# Relógio do bloqueio; os testes trocam.
_clock = time.monotonic
_FAILS: dict = {}   # operador -> [erros, bloqueado_ate, em_curso]. shortcut: em memória, reinício zera; gravar se abusarem.


def _text(v, name: str, limit: int = 80, empty: bool = False) -> str:
    if not isinstance(v, str) or CTRL_RE.search(v):
        raise ApiError(400, name + " inválido.")
    s = v.strip()
    if not empty and not s:
        raise ApiError(400, name + " vazio.")
    if len(s) > limit:
        raise ApiError(400, name + " longo demais.")
    return s


def _id(v, name: str) -> str:
    if not isinstance(v, str) or not ID_RE.match(v):
        raise ApiError(400, name + " inválido.")
    return v


def _num(v, name: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ApiError(400, name + " inválido.")
    return float(v)


def _int(v, name: str, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ApiError(400, name + " inválido.")
    return v


def _uid(prefix: str) -> str:
    return prefix + secrets.token_hex(6)


def _find(rows: list, rid):
    return next((r for r in rows if r.get("id") == rid), None)


def _cap(doc: dict, key: str, extra: int = 1) -> None:
    if len(doc[key]) + extra > MAX[key]:
        raise ApiError(400, "Limite de %s atingido." % key)


_RV = [0]   # rev que a gravação em curso recebe; só muda sob LOCK

# ---------- arquivo das OPs concluídas ----------
# Acima de ARQ_ALTO de algum teto, as OPs concluídas mais antigas (com tarefas e eventos) vão para
# producao-arquivo.json até cair a ARQ_BAIXO: o apontamento nunca para por limite. OP aberta não sai.
# Custos e Indicadores leem os dois arquivos; o principal vence quando um id aparece nos dois.
ARQ_ALTO, ARQ_BAIXO = 0.8, 0.6
ARQ_KEYS = ("ops", "tarefas", "eventos")


def _arq_path() -> Path:
    return store.data_dir() / "producao-arquivo.json"


def _arq_load() -> dict:
    found = store._read_safe(_arq_path())
    found = found if isinstance(found, dict) else {}
    return {k: found[k] if isinstance(found.get(k), list) else [] for k in ARQ_KEYS}


def _op_num(o: dict) -> int:
    m = re.fullmatch(r"OP-(\d{1,9})", str(o.get("numero")))
    return int(m.group(1)) if m else 0


def _arquivar(doc: dict) -> None:
    if not any(len(doc[k]) > MAX[k] * ARQ_ALTO for k in ARQ_KEYS):
        return
    tar_op: dict = {}
    for t in doc["tarefas"]:
        tar_op.setdefault(t.get("op"), []).append(t)
    ev_tar: dict = {}
    for e in doc["eventos"]:
        ev_tar.setdefault(e.get("tarefa"), []).append(e)

    def fim(o):   # último apontamento da OP; sem apontamento, a criação
        return max((str(e.get("t") or "") for t in tar_op.get(o["id"], []) for e in ev_tar.get(t["id"], [])),
                   default=str(o.get("criada") or ""))

    n = {k: len(doc[k]) for k in ARQ_KEYS}
    sai = []
    for o in sorted((o for o in doc["ops"] if o.get("situacao") == "concluida"), key=fim):
        if not any(n[k] > MAX[k] * ARQ_BAIXO for k in ARQ_KEYS):
            break
        ts = tar_op.get(o["id"], [])
        sai.append(o)
        n["ops"] -= 1
        n["tarefas"] -= len(ts)
        n["eventos"] -= sum(len(ev_tar.get(t["id"], [])) for t in ts)
    if not sai:
        return
    ids = {o["id"] for o in sai}
    tids = {t["id"] for o in sai for t in tar_op.get(o["id"], [])}
    arq = _arq_load()
    # sem repetir o que já foi arquivado (gravação anterior que caiu antes de enxugar o principal)
    ja_op, ja_t = {o.get("id") for o in arq["ops"]}, {t.get("id") for t in arq["tarefas"]}
    arq["ops"] += [o for o in sai if o["id"] not in ja_op]
    arq["tarefas"] += [t for t in doc["tarefas"] if t["id"] in tids and t["id"] not in ja_t]
    arq["eventos"] += [e for e in doc["eventos"] if e.get("tarefa") in tids and e.get("tarefa") not in ja_t]
    store.atomic_write(_arq_path(), json.dumps(arq, ensure_ascii=False))   # antes do principal: nada se perde
    info = doc["arquivo"] if isinstance(doc.get("arquivo"), dict) else {}
    info["planos"] = sorted(set(info.get("planos") or []) | {o.get("plan") for o in sai if isinstance(o.get("plan"), str)})
    info["numero"] = max([int(info.get("numero") or 0)] + [_op_num(o) for o in sai])
    info["ops"] = len(arq["ops"])
    doc["arquivo"] = info
    doc["ops"] = [o for o in doc["ops"] if o["id"] not in ids]
    doc["tarefas"] = [t for t in doc["tarefas"] if t["id"] not in tids]
    doc["eventos"] = [e for e in doc["eventos"] if e.get("tarefa") not in tids]


def _stamp(row: dict) -> dict:
    row["_rv"] = _RV[0]
    return row


def _check_rev(doc: dict, body: dict, target) -> None:
    rev = body.get("rev")
    if rev == doc["rev"]:
        return
    # Rev velha só recusa se a própria linha mudou depois dela.
    if not isinstance(rev, int) or isinstance(rev, bool) or (target is not None and (target.get("_rv") or 0) > rev):
        raise ApiError(409, "Alterado em outro aparelho.")


def _hash(codigo: str, sal: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", codigo.encode(), bytes.fromhex(sal), ITER).hex()


_FAILS_LOCK = threading.Lock()   # contagem de erros; o pbkdf2 roda fora do LOCK do módulo


def _check_code(op_id: str, sal: str, hsh: str, codigo) -> None:
    """A tentativa entra na conta antes do hash (em_curso): palpites em paralelo não passam de TENTATIVAS."""
    with _FAILS_LOCK:
        st = _FAILS.setdefault(op_id, [0, 0.0, 0])   # [erros, bloqueado_ate, em_curso]
        if st[1] > _clock() or st[0] + st[2] >= TENTATIVAS:
            raise ApiError(429, "Operador bloqueado por 1 minuto: muitos códigos errados.")
        st[2] += 1
    ok = False
    try:
        ok = isinstance(codigo, str) and bool(CODE_RE.match(codigo)) and hmac.compare_digest(_hash(codigo, sal), hsh)
    finally:
        with _FAILS_LOCK:
            st[2] -= 1
            if ok:   # acerto só passa fora do bloqueio: o horário que sobrou já venceu
                st[0], st[1] = 0, 0.0
            else:
                st[0] += 1
                if st[0] >= TENTATIVAS:
                    st[0], st[1] = 0, _clock() + BLOQUEIO_S
            if st == [0, 0.0, 0] and _FAILS.get(op_id) is st:
                del _FAILS[op_id]
    if not ok:
        raise ApiError(403, "Código errado.")


def _op_ativo(doc: dict, body: dict) -> dict:
    op = _find(doc["operadores"], _id(body.get("operador"), "Operador"))
    if op is None or not op.get("ativo"):
        raise ApiError(404, "Operador não encontrado.")
    return op


def _codigo_fora(body: dict) -> tuple:
    """Confere o código sem segurar o LOCK durante o pbkdf2 (~50-100 ms). Devolve o que foi conferido."""
    with LOCK:
        op = _op_ativo(_load(cache=True), body)
    conferido = (op["id"], op["sal"], op["hash"])
    _check_code(*conferido, body.get("codigo"))
    return conferido


def _operador(doc: dict, body: dict, conferido: tuple) -> dict:
    """Sob o LOCK, depois de _codigo_fora: o operador segue ativo e com o mesmo código."""
    op = _op_ativo(doc, body)
    if (op["id"], op["sal"], op["hash"]) != conferido:
        raise ApiError(409, "O código do operador mudou. Tente de novo.")
    return op


# ---------- núcleo (store.json): só lê, e marca o corte ----------

def _plans() -> list:
    return [p for p in store.load().get("plans") or [] if isinstance(p, dict)]


def _cut_list(plan: dict) -> list:
    out = []
    for c in plan.get("cutList") or []:
        if not isinstance(c, dict):
            continue
        nn = str(c.get("nn")) if isinstance(c.get("nn"), (str, int)) and not isinstance(c.get("nn"), bool) else ""
        if NN_RE.match(nn):
            out.append({"nn": nn, "key": c.get("key")[:120] if isinstance(c.get("key"), str) else ""})
    return out


def _mark_cut(plan_id: str, nn: str) -> None:
    """Mesma regra do checkbox do Planejamento (app.js cutPanel): cut[nn] e o status pela contagem."""
    with store.LOCK:   # RLock: load + save_ops sem outro aparelho no meio, então a base confere
        cur = next((p for p in _plans() if p.get("id") == plan_id), None)
        if cur is None or nn not in {c["nn"] for c in _cut_list(cur)}:
            return
        new = json.loads(json.dumps(cur))
        cut = new["cut"] if isinstance(new.get("cut"), dict) else {}
        if cut.get(nn):
            return
        cut[nn] = _now()
        new["cut"] = cut
        L = _cut_list(new)
        n = sum(1 for c in L if cut.get(c["nn"]))
        if new.get("status") != "entregue":
            new["status"] = "encaixado" if n == 0 else "em_corte" if n < len(L) else "cortado"
        store.save_ops({"plans": {"upsert": [{"item": new, "base": cur}]}})
    try:
        store.log("plan.cut", {"id": plan_id, "sheet": nn, "cut": True, "origem": "producao"})
    except (OSError, ValueError):
        pass   # o histórico não pode desfazer o apontamento


# ---------- cadastros ----------

def _save_etapa(doc: dict, row: dict) -> None:
    rid = row.get("id")
    prev = _find(doc["etapas"], rid) if rid else None
    if rid and prev is None:
        raise ApiError(404, "Etapa não encontrada.")
    if prev is None:
        _cap(doc, "etapas")
    nome = _text(row.get("nome"), "Nome", 40)
    por = row.get("por") if row.get("por") in POR else None
    if por is None:
        raise ApiError(400, "Tipo da etapa inválido.")
    if prev and prev["por"] != por and any(t.get("etapa") == prev["id"] for t in doc["tarefas"]):
        raise ApiError(400, "Etapa já tem tarefas: o tipo não muda.")
    ordem = _int(row.get("ordem", len(doc["etapas"]) + 1), "Ordem", 1, 99)
    out = {"id": prev["id"] if prev else _uid("e"), "nome": nome, "ordem": ordem, "por": por}
    if prev:
        prev.update(_stamp(out))
    else:
        doc["etapas"].append(_stamp(out))
    doc["etapas"].sort(key=lambda e: (e.get("ordem") or 0, e.get("nome") or ""))


def _del_etapa(doc: dict, rid: str) -> None:
    row = _find(doc["etapas"], rid)
    if row is None:
        raise ApiError(404, "Etapa não encontrada.")
    if any(t.get("etapa") == rid for t in doc["tarefas"]):
        raise ApiError(400, "Etapa com tarefas não pode ser apagada.")
    doc["etapas"].remove(row)


def _save_operador(doc: dict, row: dict) -> None:
    rid = row.get("id")
    prev = _find(doc["operadores"], rid) if rid else None
    if rid and prev is None:
        raise ApiError(404, "Operador não encontrado.")
    if prev is None:
        _cap(doc, "operadores")
    out = {"id": prev["id"] if prev else _uid("o"), "nome": _text(row.get("nome"), "Nome", 60),
           "ativo": row.get("ativo") is not False}
    codigo = row.get("codigo")
    if codigo not in (None, "") or prev is None:
        if not isinstance(codigo, str) or not CODE_RE.match(codigo):
            raise ApiError(400, "Código deve ter 4 dígitos.")
        out["sal"] = secrets.token_hex(16)
        out["hash"] = _hash(codigo, out["sal"])
        _FAILS.pop(out["id"], None)
    else:
        out["sal"], out["hash"] = prev["sal"], prev["hash"]
    if prev:
        prev.update(_stamp(out))
    else:
        doc["operadores"].append(_stamp(out))


# ---------- OP ----------

def _arquivo(doc: dict) -> dict:
    return doc["arquivo"] if isinstance(doc.get("arquivo"), dict) else {}


def _next_numero(doc: dict) -> str:
    # o número das OPs arquivadas conta: OP nova nunca repete número
    n = max([int(_arquivo(doc).get("numero") or 0)] + [_op_num(o) for o in doc["ops"]])
    return "OP-%04d" % (n + 1)


def _gerar(doc: dict, plan_id: str) -> dict:
    plan = next((p for p in _plans() if p.get("id") == plan_id), None)
    if plan is None:
        raise ApiError(404, "Planejamento não encontrado.")
    cut = _cut_list(plan)
    if not cut:
        raise ApiError(400, "Planejamento sem encaixe salvo.")
    op = next((o for o in doc["ops"] if o.get("plan") == plan_id), None)
    if op is None and plan_id in (_arquivo(doc).get("planos") or []):
        raise ApiError(409, "A OP deste planejamento já foi concluída e arquivada.")
    if op is None:
        _cap(doc, "ops")
        numero = plan.get("op") if isinstance(plan.get("op"), str) and 0 < len(plan["op"].strip()) <= 40 \
            and not CTRL_RE.search(plan["op"]) else _next_numero(doc)
        due = plan.get("due") if isinstance(plan.get("due"), str) and DATE_RE.match(plan["due"]) else ""
        cli = plan.get("client") if isinstance(plan.get("client"), str) else ""
        op = _stamp({"id": _uid("op"), "plan": plan_id, "numero": numero.strip(), "cliente": CTRL_RE.sub(" ", cli)[:120],
                     "prazo": due, "criada": _now(), "situacao": "aberta"})
        doc["ops"].append(op)
    have = {(t.get("etapa"), t.get("chapa"), t.get("produto")) for t in doc["tarefas"] if t.get("op") == op["id"]}
    items = [(i["id"], int(i.get("qty") or 1)) for i in plan.get("items") or []
             if isinstance(i, dict) and isinstance(i.get("id"), str) and ID_RE.match(i["id"])
             and isinstance(i.get("qty", 1), int) and not isinstance(i.get("qty"), bool) and 0 < i.get("qty", 1) <= 100000]
    new = []
    for e in doc["etapas"]:
        if e["por"] == "chapa":
            rows = [(c["nn"], c["key"], None, 1) for c in cut]
        else:
            rows = [(None, "", pid, q) for pid, q in items]
        for nn, key, pid, q in rows:
            if (e["id"], nn, pid) in have:
                continue
            new.append(_stamp({"id": _uid("t"), "op": op["id"], "etapa": e["id"], "chapa": nn, "key": key,
                               "produto": pid, "qtd": q, "situacao": "fila", "boas": 0, "refugo": 0}))
    if len(new) > MAX_TAREFAS_OP:
        raise ApiError(400, "Tarefas demais para uma OP.")
    _cap(doc, "tarefas", len(new))
    doc["tarefas"].extend(new)
    if new and op["situacao"] == "concluida":
        op["situacao"] = "em_andamento"
        _stamp(op)
    return op


# ---------- apontamento ----------

PASSO = {"iniciar": ("fila",), "pausar": ("andamento",), "retomar": ("pausada",), "concluir": ("andamento", "pausada")}
DEPOIS = {"iniciar": "andamento", "pausar": "pausada", "retomar": "andamento", "concluir": "concluida"}


def _apontar(doc: dict, body: dict, conferido: tuple) -> None:
    tarefa = _find(doc["tarefas"], _id(body.get("tarefa"), "Tarefa"))
    if tarefa is None:
        raise ApiError(404, "Tarefa não encontrada.")
    acao = body.get("acao")
    if acao not in ACOES:
        raise ApiError(400, "Ação inválida.")
    motivo = ""
    if acao == "pausar":
        motivo = body.get("motivo")
        if motivo not in MOTIVOS:
            raise ApiError(400, "Motivo da pausa inválido.")
    if acao == "concluir":
        boas = _int(body.get("boas"), "Quantidade boa", 0, 1000000)
        refugo = _int(body.get("refugo", 0), "Refugo", 0, 1000000)
    _check_rev(doc, body, tarefa)
    op = _operador(doc, body, conferido)
    if tarefa["situacao"] not in PASSO[acao]:
        raise ApiError(409, "A tarefa está %s." % tarefa["situacao"])
    _cap(doc, "eventos")
    t = _now()
    doc["eventos"].append({"t": t, "tarefa": tarefa["id"], "operador": op["id"], "acao": acao, "motivo": motivo})
    tarefa["situacao"] = DEPOIS[acao]
    if acao == "concluir":
        tarefa["boas"], tarefa["refugo"] = boas, refugo
    _stamp(tarefa)
    ordem = _find(doc["ops"], tarefa["op"])
    if ordem:
        mine = [x for x in doc["tarefas"] if x.get("op") == ordem["id"]]
        sit = "concluida" if all(x["situacao"] == "concluida" for x in mine) else "em_andamento"
        if ordem["situacao"] != sit:
            ordem["situacao"] = sit
            _stamp(ordem)
    if acao != "concluir":
        return
    real = calc.tempo_real(doc["eventos"], tarefa["id"])
    if tarefa.get("produto") and real > 0 and len(doc["tempos"]) < MAX["tempos"]:
        un = round(real / max(1, tarefa.get("qtd") or 1), 1)
        doc["tempos"].append({"produto": tarefa["produto"], "etapa": tarefa["etapa"], "tn_s": un, "tp_s": un,
                              "ritmo": 1.0, "tol": 0.0, "ciclos_s": [un], "origem": "apontamento", "em": t})
    if tarefa["etapa"] == "corte" and tarefa.get("chapa") and ordem:
        doc["_cut"] = (ordem["plan"], tarefa["chapa"])   # marcado depois de gravar o producao.json


# ---------- cronoanálise ----------

def _crono_args(body: dict) -> tuple:
    ciclos = body.get("ciclos_s")
    if not isinstance(ciclos, list) or not 2 <= len(ciclos) <= MAX_CICLOS:
        raise ApiError(400, "Marque de 2 a %d ciclos." % MAX_CICLOS)
    ciclos = [round(_num(c, "Ciclo", 0.01, 86400), 2) for c in ciclos]
    return ciclos, _num(body.get("ritmo"), "Ritmo", 0.1, 3), _num(body.get("tol"), "Tolerância", 0, 2)


def _salvar_tempo(doc: dict, body: dict) -> None:
    produto = _id(body.get("produto"), "Produto")
    if not any(isinstance(p, dict) and p.get("id") == produto for p in store.load().get("products") or []):
        raise ApiError(404, "Produto não encontrado.")
    etapa = _find(doc["etapas"], _id(body.get("etapa"), "Etapa"))
    if etapa is None:
        raise ApiError(404, "Etapa não encontrada.")
    ciclos, ritmo, tol = _crono_args(body)
    r = calc.crono(ciclos, ritmo, tol)
    doc["tempos"] = [x for x in doc["tempos"] if not (x.get("produto") == produto and x.get("etapa") == etapa["id"]
                                                       and x.get("origem") == "cronoanalise")]
    _cap(doc, "tempos")
    doc["tempos"].append({"produto": produto, "etapa": etapa["id"], "tn_s": round(r["tn"], 2), "tp_s": round(r["tp"], 2),
                          "ritmo": ritmo, "tol": tol, "ciclos_s": ciclos, "origem": "cronoanalise", "em": _now()})


# ---------- leitura ----------

def _view(doc: dict, operador: bool = False) -> dict:
    """operador=True: vista do tablet do chão, sem planejamentos nem cronoanálise e só operadores ativos (nome e id).
    O chão só recebe as OPs não concluídas e as tarefas delas (as concluídas da OP entram: % e tempo do bloco)."""
    agora = _now()
    por_tarefa: dict = {}
    for e in doc["eventos"]:
        por_tarefa.setdefault(e.get("tarefa"), []).append(e)
    tps = calc.tp_indice(doc["tempos"])
    ops_doc, tarefas = doc["ops"], doc["tarefas"]
    if operador:
        ops_doc = [o for o in ops_doc if o.get("situacao") != "concluida"]
        ativas = {o.get("id") for o in ops_doc}
        tarefas = [t for t in tarefas if t.get("op") in ativas]
    tempo = {}
    for t in tarefas:
        ev = por_tarefa.get(t["id"], [])
        fechado = calc.tempo_real(ev, t["id"])
        vivo = calc.tempo_real(ev, t["id"], agora)
        ef = None
        if t["situacao"] == "concluida":   # TP gravado antes da conclusão: o apontamento da própria tarefa não conta
            fim = next((e.get("t") for e in reversed(ev) if e.get("acao") == "concluir"), None)
            ef = calc.eficiencia(calc.tp_de(tps, t.get("produto"), t.get("etapa"), fim), t.get("qtd") or 1, fechado)
        tempo[t["id"]] = {"s": round(fechado), "aberto": round(vivo - fechado), "ef": None if ef is None else round(ef, 3)}
    st = store.load()
    usadas = {o.get("plan") for o in doc["ops"]} | set(_arquivo(doc).get("planos") or [])
    produtos = {p["id"]: str(p.get("name") or "")[:120] for p in st.get("products") or []
                if isinstance(p, dict) and isinstance(p.get("id"), str)}
    # nome do planejamento só na resposta (não grava): OP antiga ganha o nome, planejamento apagado fica ""
    nomes_plano = {p["id"]: str(p.get("name") or "")[:120] for p in st.get("plans") or []
                   if isinstance(p, dict) and isinstance(p.get("id"), str)}
    ops = []
    for o in ops_doc:
        row = dict(o, plano=nomes_plano.get(o.get("plan"), ""))
        if o.get("situacao") != "concluida":
            row["enc"] = _enc(o.get("plan"))   # um stat por OP aberta (as que o chão desenha)
        ops.append(row)
    if operador:
        return {
            "rev": doc["rev"],
            "etapas": doc["etapas"],
            "operadores": [{"id": o["id"], "nome": o["nome"], "ativo": True} for o in doc["operadores"] if o.get("ativo", True)],
            "ops": ops,
            "tarefas": tarefas,
            "eventos": doc["eventos"][-100:],
            "tempos": [],   # cronoanálise fica no escritório; lista vazia para a tela não quebrar
            "tempo": tempo,
            "produtos": produtos,
            "motivos": list(MOTIVOS),
        }
    planos = []
    for p in _plans():
        L = _cut_list(p) if isinstance(p.get("id"), str) else []
        if not L:
            continue
        due = p.get("due") if isinstance(p.get("due"), str) and DATE_RE.match(p["due"]) else ""
        # só leitura para a busca e os filtros do Gerar OP; texto vai como dado (a tela usa textContent)
        nomes = [produtos[i["id"]][:60] for i in p.get("items") or []
                 if isinstance(i, dict) and isinstance(i.get("id"), str) and produtos.get(i["id"])]
        planos.append({"id": p["id"], "nome": str(p.get("name") or "")[:120], "op": str(p.get("op") or "")[:40],
                       "cliente": str(p.get("client") or "")[:120], "chapas": len(L), "gerada": p["id"] in usadas,
                       "prazo": due, "status": str(p.get("status") or "")[:20],
                       "materiais": list(dict.fromkeys(c["key"] for c in L if c["key"]))[:10],
                       "produtos": list(dict.fromkeys(nomes))[:20]})
    return {
        "rev": doc["rev"],
        "etapas": doc["etapas"],
        # hash e sal nunca saem do servidor
        "operadores": [{"id": o["id"], "nome": o["nome"], "ativo": o.get("ativo", True), "_rv": o.get("_rv", 0)}
                       for o in doc["operadores"]],
        "ops": ops,
        "tarefas": doc["tarefas"],
        "eventos": doc["eventos"][-100:],
        "tempos": doc["tempos"],
        "tempo": tempo,
        "planos": planos,
        "arquivadas": int(_arquivo(doc).get("ops") or 0),
        "produtos": produtos,
        "motivos": list(MOTIVOS),
    }


def _chapa(doc: dict, tarefa_id: str) -> dict:
    """Pedido do desenho da chapa de uma tarefa "por chapa", com a anterior e a próxima da mesma OP e etapa.
    Roda sob o LOCK e só olha o producao.json; o encaixe é lido e desenhado em _desenho, fora da trava."""
    t = _find(doc["tarefas"], tarefa_id)
    if t is None:
        raise ApiError(404, "Tarefa não encontrada.")
    etapa = _find(doc["etapas"], t.get("etapa"))
    if etapa is None or etapa.get("por") != "chapa":
        raise ApiError(400, "Essa tarefa não é de uma chapa.")
    op = _find(doc["ops"], t.get("op"))
    nn, key = t.get("chapa"), t.get("key")
    if op is None or not isinstance(nn, str) or not isinstance(key, str):
        raise ApiError(404, "Chapa da tarefa não encontrada.")
    irmas = sorted((x for x in doc["tarefas"] if x.get("op") == t["op"] and x.get("etapa") == t["etapa"]
                    and isinstance(x.get("chapa"), str)), key=lambda x: (len(x["chapa"]), x["chapa"]))
    i = irmas.index(t)
    seq = {"atual": i + 1, "total": len(irmas), "anterior": irmas[i - 1]["id"] if i > 0 else None,
           "proxima": irmas[i + 1]["id"] if i + 1 < len(irmas) else None}
    return {"plan": op.get("plan"), "nn": nn, "key": key, "seq": seq}


_CH: dict = {}   # desenho por (encaixe, cadastro, chapa, tetos): o tablet pede a mesma miniatura muitas vezes
CH_MAX = 256


def _sig(path: Path):
    try:
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _enc(plan) -> int:
    """mtime (ms) do arquivo do encaixe: o tablet joga fora a miniatura guardada quando ele muda.
    Em ms porque o número do JS só é exato até 2^53 (o mtime em ns passa disso)."""
    if not isinstance(plan, str) or not ID_RE.match(plan):
        return 0
    s = _sig(store.data_dir() / ("plan_%s.json" % plan))
    return s[1] // 1_000_000 if s else 0


def _desenho(ped: dict) -> dict:
    """Lê o encaixe e o cadastro e desenha a chapa, com cache pela data dos dois arquivos. Sem o LOCK do módulo."""
    sem = ApiError(404, "Encaixe dessa chapa não encontrado. Salve o encaixe no Planejamento.")
    plan = ped["plan"]
    if not isinstance(plan, str) or not ID_RE.match(plan):
        raise sem
    ck = (_sig(store.data_dir() / ("plan_%s.json" % plan)), _sig(store.data_dir() / "store.json"),
          ped["nn"], ped["key"], MAX_PECAS_CHAPA, MAX_PONTOS_CHAPA)
    out = _CH.get(ck)
    if out is None:
        try:
            nest_doc = store.load_project(plan, "plan")   # check_id valida o id antes de montar o caminho
        except (OSError, ValueError):
            raise sem
        try:
            nomes = {p["id"]: str(p.get("name") or "")[:200] for p in store.load().get("products") or []
                     if isinstance(p, dict) and isinstance(p.get("id"), str)}
        except (OSError, ValueError):
            nomes = {}   # sem nomes do cadastro: usa o começo do nome da peça
        try:
            out = calc.chapa(nest_doc, ped["nn"], ped["key"], nomes, MAX_PECAS_CHAPA, MAX_PONTOS_CHAPA)
        except calc.GrandeDemais:
            raise ApiError(413, "Encaixe grande demais para o tablet.")
        except (TypeError, KeyError, IndexError, AttributeError, ValueError):
            raise sem   # arquivo do planejamento com forma inesperada
        if out is None:
            raise sem
        if len(_CH) >= CH_MAX:
            _CH.clear()
        _CH[ck] = out
    return dict(out, seq=ped["seq"])


# Contrato com o server.py do núcleo (módulo local genérico).
STATIC = ("producao.js", "producao.css")   # api.py, cálculo e testes não saem
PAGE = ("producao.css", "producao.js")
REV_FILE = "producao.json"


def handle(method: str, rest: str, body: dict, ctx: dict) -> dict:
    """/api/local/producao/<rest>. GET: "" (tudo), fila/<etapa> e chapa/<tarefa>. O resto é POST."""
    if not isinstance(body, dict):
        raise ApiError(400, "Pedido inválido.")
    # segunda trava (a primeira é o _operador_ok do server.py): o tablet do chão só aponta
    operador = ctx.get("papel") == "operador"
    if operador and not (method == "GET" and (rest == "" or rest.startswith(("fila/", "chapa/")))
                         or method == "POST" and rest in ("entrar", "apontar")):
        raise ApiError(403, "Aparelho do chão de fábrica: só apontamento.")
    conferido = _codigo_fora(body) if method == "POST" and rest in ("entrar", "apontar") else None
    if method == "GET" and rest.startswith("chapa/"):
        with LOCK:
            ped = _chapa(_load(cache=True), _id(rest[len("chapa/"):], "Tarefa"))
        return _desenho(ped)   # ler o encaixe e desenhar não segura os apontamentos
    with LOCK:
        doc = _load(cache=method == "GET")
        if method == "GET":
            if rest == "":
                return _view(doc, operador)
            if rest.startswith("fila/"):
                etapa = _id(rest[len("fila/"):], "Etapa")
                if _find(doc["etapas"], etapa) is None:
                    raise ApiError(404, "Etapa não encontrada.")
                return {"rev": doc["rev"], "tarefas": [t for t in doc["tarefas"]
                                                       if t.get("etapa") == etapa and t["situacao"] != "concluida"]}
            raise ApiError(404, "Caminho da produção desconhecido.")
        if method != "POST":
            raise ApiError(404, "Caminho da produção desconhecido.")
        if rest == "entrar":   # confere o código; não grava nada
            op = _operador(doc, body, conferido)
            return {"id": op["id"], "nome": op["nome"]}
        if rest == "crono/calcular":
            return calc.crono(*_crono_args(body))
        _RV[0] = int(doc["rev"]) + 1
        if rest == "etapa/salvar" or rest == "operador/salvar":
            row = body.get("row")
            if not isinstance(row, dict):
                raise ApiError(400, "Registro inválido.")
            key = "etapas" if rest == "etapa/salvar" else "operadores"
            rid = row.get("id")
            if rid is not None:
                _id(rid, "Id")
            _check_rev(doc, body, _find(doc[key], rid) if rid else None)
            (_save_etapa if key == "etapas" else _save_operador)(doc, row)
        elif rest == "etapa/apagar":
            rid = _id(body.get("id"), "Etapa")
            _check_rev(doc, body, _find(doc["etapas"], rid))
            _del_etapa(doc, rid)
        elif rest == "op/gerar":
            plan_id = _id(body.get("plan"), "Planejamento")
            _check_rev(doc, body, next((o for o in doc["ops"] if o.get("plan") == plan_id), None))
            _gerar(doc, plan_id)
        elif rest == "apontar":
            _apontar(doc, body, conferido)
        elif rest == "tempo/salvar":
            _check_rev(doc, body, None)
            _salvar_tempo(doc, body)
        else:
            raise ApiError(404, "Caminho da produção desconhecido.")
        cut = doc.pop("_cut", None)
        doc["rev"] = int(doc["rev"]) + 1
        _arquivar(doc)
        _write(doc)
        if cut:
            _mark_cut(*cut)
        return _view(doc, operador)
