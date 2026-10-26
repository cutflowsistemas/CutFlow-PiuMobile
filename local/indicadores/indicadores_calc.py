"""Contas do painel de indicadores. Funções puras: recebem os dados já lidos e devolvem números.

Nada aqui grava arquivo. Campo ausente ou estranho vira zero/None, nunca exceção.
"""

from __future__ import annotations

import datetime as _dt
import math
from datetime import date, datetime, timedelta

STATUS = ("planejado", "encaixado", "em_corte", "cortado", "entregue")
LIST_MAX = 200     # linhas por lista na resposta
TOP_MAX = 10


def _s(v, limit: int = 200) -> str:
    return v[:limit] if isinstance(v, str) else ""


def _f(v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return 0.0
    return float(v)


def when(v):
    """ISO (com ou sem fuso, com Z) -> datetime local sem fuso; None se não for data."""
    if not isinstance(v, str) or not 10 <= len(v) <= 40:
        return None
    s = v.strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        try:
            d = datetime.fromisoformat(s[:10])
        except ValueError:
            return None
    if d.tzinfo is not None:
        d = d.astimezone().replace(tzinfo=None)
    return d


def day_of(v):
    d = when(v)
    return d.date() if d else None


def plan_status(p: dict) -> str:
    s = p.get("status")
    return s if s in STATUS else "planejado"


def is_late(p: dict, today: date) -> bool:
    due = day_of(p.get("due"))
    return due is not None and due < today and plan_status(p) != "entregue"


def material_of(key: str) -> str:
    return key.split(" · ")[0].strip() if key else ""


def _ring_area(r) -> float:
    try:
        n = len(r)
        return sum(_f(r[i][0]) * _f(r[(i + 1) % n][1]) - _f(r[(i + 1) % n][0]) * _f(r[i][1]) for i in range(n)) / 2
    except (TypeError, IndexError, KeyError):
        return 0.0


def sheet_area(g) -> float:
    """Igual ao sheetArea do app.js: contorno desenhado menos os recortes, ou w × h."""
    if not isinstance(g, dict):
        return 0.0
    sh = g.get("shape")
    if isinstance(sh, dict) and isinstance(sh.get("outline"), list):
        holes = sh.get("holes") if isinstance(sh.get("holes"), list) else []
        return max(0.0, abs(_ring_area(sh["outline"])) - sum(abs(_ring_area(h)) for h in holes))
    return max(0.0, _f(g.get("w")) * _f(g.get("h")))


def sheets_of_plan(doc: dict) -> dict:
    """nn -> {key, area, used, pieces: {produto_id: n}, area_by_prod}. Mesma numeração do sheetSeq do app.js."""
    if not isinstance(doc, dict):
        return {}
    nest = doc.get("nest") if isinstance(doc.get("nest"), dict) else {}
    res = nest.get("res") if isinstance(nest.get("res"), dict) else {}
    groups = doc.get("groups") if isinstance(doc.get("groups"), dict) else {}
    parts = {}
    for p in doc.get("parts") or []:
        if isinstance(p, dict) and p.get("id") is not None and not isinstance(p.get("id"), (dict, list)):
            parts[p["id"]] = p
    rows = []
    for gi, (key, g) in enumerate(res.items()):
        sheets = g.get("sheets") if isinstance(g, dict) else None
        if not isinstance(sheets, list):
            continue
        for i, sh in enumerate(sheets):
            placed = [parts.get(q.get("id")) for q in sh if isinstance(q, dict)] if isinstance(sh, list) else []
            placed = [p for p in placed if p is not None]
            ranks = [p.get("rank") for p in placed if isinstance(p.get("rank"), (int, float)) and math.isfinite(p.get("rank"))]
            rows.append((min([1e9] + ranks), gi, i, key, placed))
    rows.sort(key=lambda x: (x[0], x[1], x[2]))
    width = max(2, len(str(len(rows))))
    out = {}
    for n, (_, _, _, key, placed) in enumerate(rows):
        pcs, area = {}, {}
        for p in placed:
            pid = _s(p.get("product"), 64)
            pcs[pid] = pcs.get(pid, 0) + 1
            area[pid] = area.get(pid, 0.0) + _f(p.get("A"))
        out[str(n + 1).zfill(width)] = {"key": _s(key), "area": sheet_area(groups.get(key)),
                                        "used": sum(area.values()), "pieces": pcs, "area_by_prod": area}
    return out


# ---------- regra do tempo real e do TP ----------
# Cópia idêntica em producao_calc, custos_calc e indicadores_calc (os módulos não importam um do outro);
# tests/test_tempo_real_equiv.py confere que o código é o mesmo nos três e roda os mesmos casos.

def _ts(t):
    """Segundos desde a época. Hora sem fuso é a hora local; com fuso (ou Z), convertida. None se inválida."""
    if not isinstance(t, str) or len(t) > 40:
        return None
    try:
        return _dt.datetime.fromisoformat(t[:-1] + "+00:00" if t.endswith("Z") else t).timestamp()
    except ValueError:
        return None


def tempo_real(eventos, tarefa, agora=None) -> float:
    """Segundos em andamento: soma de cada iniciar|retomar até o pausar|concluir seguinte, por ordem de horário
    (empate mantém a ordem gravada; `t` inválido fica de fora). Com `agora`, o trecho aberto conta até ele."""
    evs = [(ts, e.get("acao")) for e in (eventos if isinstance(eventos, list) else [])
           if isinstance(e, dict) and e.get("tarefa") == tarefa and (ts := _ts(e.get("t"))) is not None]
    evs.sort(key=lambda x: x[0])
    total, aberto = 0.0, None
    for ts, acao in evs:
        if acao in ("iniciar", "retomar"):
            if aberto is None:
                aberto = ts
        elif acao in ("pausar", "concluir") and aberto is not None:
            total += max(0.0, ts - aberto)
            aberto = None
    fim = _ts(agora)
    if aberto is not None and fim is not None:
        total += max(0.0, fim - aberto)
    return total


def tp_indice(tempos) -> dict:
    """(produto, etapa) -> [(cronoanálise?, em, tp_s)] dos registros com TP válido, para tp_de não varrer tudo."""
    out = {}
    for x in tempos if isinstance(tempos, list) else []:
        tp = x.get("tp_s") if isinstance(x, dict) else None
        if isinstance(tp, bool) or not isinstance(tp, (int, float)) or not math.isfinite(tp) or tp <= 0:
            continue
        k = (x.get("produto"), x.get("etapa"))
        if isinstance(k[0], (str, type(None))) and isinstance(k[1], str):
            out.setdefault(k, []).append((x.get("origem") == "cronoanalise", _ts(x.get("em")), float(tp)))
    return out


def tp_de(indice: dict, produto, etapa, antes=None):
    """TP (s por unidade): a cronoanálise vence; sem ela, o apontamento mais recente (empate: o último gravado).
    `antes` (ISO): só apontamento gravado antes dele, para a tarefa não medir contra o próprio tempo. None sem TP."""
    lim = _ts(antes)
    melhor, chave = None, None
    for crono, em, tp in indice.get((produto, etapa), ()):
        if not crono and lim is not None and (em is None or em >= lim):
            continue
        k = (crono, -math.inf if em is None else em)
        if chave is None or k >= chave:
            melhor, chave = tp, k
    return melhor


def _ord(t) -> float:
    v = _ts(t)
    return -math.inf if v is None else v


def _intervals(evs):
    """[(operador, início, fim)] dos trechos em andamento, já fechados, em segundos (_ts, a regra do tempo_real)."""
    out, start, who = [], None, ""
    for ev in evs:
        acao, t = ev.get("acao"), _ts(ev.get("t"))
        if t is None:
            continue
        if acao in ("iniciar", "retomar") and start is None:
            start, who = t, _s(ev.get("operador"), 64)
        elif acao in ("pausar", "concluir") and start is not None:
            out.append((who, start, t))
            start = None
    return out


def _rows(L) -> list:
    return [r for r in (L if isinstance(L, list) else []) if isinstance(r, dict)]


def producao(prod: dict, de: date, ate: date, now: datetime, mat: str, cli: str, plan_ids) -> dict:
    """Painéis que dependem do data/producao.json."""
    etapas = {_s(e.get("id"), 64): _s(e.get("nome")) for e in _rows(prod.get("etapas"))}
    opers = {_s(o.get("id"), 64): _s(o.get("nome")) for o in _rows(prod.get("operadores"))}
    ops = {}
    for o in _rows(prod.get("ops")):
        if cli and _s(o.get("cliente")) != cli and o.get("plan") not in plan_ids:
            continue
        ops[_s(o.get("id"), 64)] = o
    tarefas = [t for t in _rows(prod.get("tarefas")) if _s(t.get("op"), 64) in ops and (not mat or _s(t.get("key")) == mat)]
    eventos = _rows(prod.get("eventos"))
    by_task = {}
    for ev in sorted(eventos, key=lambda e: _ord(e.get("t"))):
        by_task.setdefault(ev.get("tarefa"), []).append(ev)
    tps = tp_indice(prod.get("tempos"))
    in_period = lambda d: d is not None and de <= d.date() <= ate

    ao_vivo, ef_op, ef_et, op_tot, paradas = [], {}, {}, {}, {}
    for t in tarefas:
        tid = t.get("id")
        evs = by_task.get(tid, [])
        sit = t.get("situacao")
        op = ops[_s(t.get("op"), 64)]
        if sit in ("andamento", "pausada") and evs:
            last = evs[-1]
            ao_vivo.append({"tarefa": _s(tid, 64), "op": _s(op.get("numero"), 60), "etapa": etapas.get(_s(t.get("etapa"), 64)) or _s(t.get("etapa")),
                            "chapa": _s(t.get("chapa"), 20), "key": _s(t.get("key")), "operador": opers.get(_s(last.get("operador"), 64)) or "",
                            "situacao": sit, "motivo": _s(last.get("motivo")) if sit == "pausada" else "", "desde": _s(last.get("t"), 40),
                            "segundos": max(0, int((now - (when(last.get("t")) or now)).total_seconds()))})
        # paradas: do pausar ao retomar|concluir seguinte (aberta conta até agora)
        for i, ev in enumerate(evs):
            t0 = when(ev.get("t"))
            if ev.get("acao") != "pausar" or not in_period(t0):
                continue
            t1 = next((when(x.get("t")) for x in evs[i + 1:] if x.get("acao") in ("retomar", "concluir", "iniciar")), None) or now
            m = _s(ev.get("motivo"), 60).strip() or "sem motivo"
            p = paradas.setdefault(m, [0.0, 0])
            p[0] += max(0.0, (t1 - t0).total_seconds())
            p[1] += 1
        ivs = _intervals(evs)
        real = sum(b - a for _, a, b in ivs)
        fim = next((e.get("t") for e in reversed(evs) if e.get("acao") == "concluir"), None)
        prev_unit = tp_de(tps, t.get("produto") if isinstance(t.get("produto"), str) else None, _s(t.get("etapa"), 64),
                          fim if isinstance(fim, str) else None)   # concluída: só TP gravado antes dela
        qtd = _f(t.get("qtd")) or 1.0
        prev = prev_unit * qtd if prev_unit else None
        tot = op_tot.setdefault(_s(op.get("id"), 64), {"prev": 0.0, "real": 0.0, "fim": None, "sem_tp": 0})
        tot["real"] += real
        if prev is None:
            tot["sem_tp"] += 1
        else:
            tot["prev"] += prev
        done = next((when(e.get("t")) for e in reversed(evs) if e.get("acao") == "concluir"), None)
        if done and (tot["fim"] is None or done > tot["fim"]):
            tot["fim"] = done
        if sit != "concluida" or prev is None or real <= 0 or not in_period(done):
            continue
        e = ef_et.setdefault(_s(t.get("etapa"), 64), [0.0, 0.0])
        e[0] += prev
        e[1] += real
        for who, a, b in ivs:   # previsto rateado pelo tempo de cada operador na tarefa
            s = b - a
            o = ef_op.setdefault(who, [0.0, 0.0])
            o[0] += prev * s / real
            o[1] += s

    def ef(rows, names):
        return sorted(({"nome": names.get(k) or k or "?", "previsto_s": round(v[0], 1), "real_s": round(v[1], 1),
                        "eficiencia": round(v[0] / v[1] * 100, 1) if v[1] else None} for k, v in rows.items()),
                      key=lambda r: -(r["eficiencia"] or 0))[:LIST_MAX]

    total_p = sum(v[0] for v in paradas.values())
    pareto, acc = [], 0.0
    for m, (s, n) in sorted(paradas.items(), key=lambda x: -x[1][0])[:LIST_MAX]:
        acc += s
        pareto.append({"motivo": m, "segundos": round(s, 1), "vezes": n, "acumulado": round(acc / total_p * 100, 1) if total_p else 0.0})

    por_op, leads = [], []
    for oid, o in ops.items():
        tot = op_tot.get(oid)
        criada = when(o.get("criada"))
        lead = None
        if tot and o.get("situacao") == "concluida" and tot["fim"] and criada:
            lead = max(0.0, (tot["fim"] - criada).total_seconds())
        # entra a OP ainda aberta ou a que andou/terminou no período
        if o.get("situacao") == "concluida" and not in_period(tot["fim"] if tot else None) and not in_period(criada):
            continue
        if lead is not None and in_period(tot["fim"]):
            leads.append(lead)
        por_op.append({"id": oid, "numero": _s(o.get("numero"), 60), "cliente": _s(o.get("cliente")), "plan": _s(o.get("plan"), 64),
                       "situacao": _s(o.get("situacao"), 20), "previsto_s": round(tot["prev"], 1) if tot else 0.0,
                       "real_s": round(tot["real"], 1) if tot else 0.0, "sem_tp": tot["sem_tp"] if tot else 0,
                       "lead_s": round(lead, 1) if lead is not None else None})
    ao_vivo.sort(key=lambda r: -r["segundos"])
    return {"ao_vivo": ao_vivo[:LIST_MAX], "eficiencia_operador": ef(ef_op, opers), "eficiencia_etapa": ef(ef_et, etapas),
            "paradas": pareto, "ops": por_op[:LIST_MAX], "lead_medio_s": round(sum(leads) / len(leads), 1) if leads else None}


def painel(store_doc: dict, plan_doc, exports, prod, de: date, ate: date, mat: str = "", cli: str = "", now: datetime | None = None) -> dict:
    """plan_doc(id) -> documento do planejamento (ou {}); exports = registros de exportação; prod = producao.json ou None."""
    now = now or datetime.now()
    today = now.date()
    plans = _rows(store_doc.get("plans"))
    names = {_s(p.get("id"), 64): _s(p.get("name")) for p in _rows(store_doc.get("products"))}
    clientes = sorted({_s(p.get("client")).strip() for p in plans} - {""})
    keys_all = set()
    for p in plans:
        keys_all.update(_s(c.get("key")) for c in _rows(p.get("cutList")))

    sel = []
    for p in plans:
        if cli and _s(p.get("client")).strip() != cli:
            continue
        if mat and mat not in {_s(c.get("key")) for c in _rows(p.get("cutList"))}:
            continue
        sel.append(p)

    status = {s: 0 for s in STATUS}
    for p in sel:
        status[plan_status(p)] += 1
    funil = [{"status": s, "n": sum(1 for p in sel if STATUS.index(plan_status(p)) >= i)} for i, s in enumerate(STATUS)]

    dias = {}
    d = de
    while d <= ate:
        dias[d.isoformat()] = 0
        d += timedelta(days=1)
    by_key, by_prod = {}, {}
    sheets = used = area = 0.0
    lista = []
    for p in sel:
        cut = p.get("cut") if isinstance(p.get("cut"), dict) else {}
        hits = [(str(nn)[:20], day_of(t)) for nn, t in cut.items()]
        hits = [(nn, dd) for nn, dd in hits if dd is not None and de <= dd <= ate]
        info = {}
        if hits:
            try:
                info = sheets_of_plan(plan_doc(_s(p.get("id"), 64)))
            except Exception:   # documento ruim de um planejamento não derruba o painel
                info = {}
        keys_cut = {_s(c.get("nn"), 20): _s(c.get("key")) for c in _rows(p.get("cutList"))}
        n_hit = 0
        for nn, dd in hits:
            sh = info.get(nn)
            key = sh["key"] if sh else keys_cut.get(nn, "")
            if mat and key != mat:
                continue
            n_hit += 1
            sheets += 1
            dias[dd.isoformat()] += 1
            k = by_key.setdefault(key or "?", [0, 0.0, 0.0])
            k[0] += 1
            if sh and sh["area"] > 0:
                k[1] += sh["used"]
                k[2] += sh["area"]
                used += sh["used"]
                area += sh["area"]
                for pid, n in sh["pieces"].items():
                    r = by_prod.setdefault(pid, [0, 0.0])
                    r[0] += n
                    r[1] += sh["area_by_prod"].get(pid, 0.0)
        cl = _rows(p.get("cutList"))
        late = is_late(p, today)
        touched = n_hit or late or de <= (day_of(p.get("statusAt")) or day_of(p.get("createdAt")) or date.min) <= ate
        if touched or plan_status(p) != "entregue":
            lista.append({"id": _s(p.get("id"), 64), "nome": _s(p.get("name")), "cliente": _s(p.get("client")), "op": _s(p.get("op"), 60),
                          "prazo": _s(p.get("due"), 10), "status": plan_status(p), "atrasado": late,
                          "cortadas": sum(1 for c in cl if cut.get(_s(c.get("nn"), 20))), "chapas": len(cl), "no_periodo": n_hit})
    lista.sort(key=lambda r: (not r["atrasado"], r["prazo"] or "9999", r["nome"]))

    n_exp = 0
    for e in exports if isinstance(exports, list) else []:
        dd = day_of(e.get("t")) if isinstance(e, dict) else None
        if dd and de <= dd <= ate:
            n_exp += 1

    out = {
        "periodo": {"de": de.isoformat(), "ate": ate.isoformat()},
        "filtros": {"material": mat, "cliente": cli},
        "opcoes": {"materiais": sorted(keys_all - {""})[:LIST_MAX], "clientes": clientes[:LIST_MAX]},
        "cards": {"status": status, "total": len(sel), "atrasados": sum(1 for p in sel if is_late(p, today)),
                  "chapas": int(sheets), "aproveitamento": round(used / area * 100, 1) if area else None,
                  "refugo_m2": round((area - used) / 1e6, 3), "exportacoes": n_exp},
        "dias": [{"dia": k, "chapas": v} for k, v in dias.items()],
        "por_material": sorted(({"key": k, "chapas": v[0], "aproveitamento": round(v[1] / v[2] * 100, 1) if v[2] else None}
                                for k, v in by_key.items()), key=lambda r: (-r["chapas"], r["key"]))[:LIST_MAX],
        "produtos": sorted(({"nome": names.get(pid) or ("Sem produto" if not pid else pid), "pecas": v[0], "area_m2": round(v[1] / 1e6, 3)}
                            for pid, v in by_prod.items()), key=lambda r: (-r["pecas"], r["nome"]))[:TOP_MAX],
        "funil": funil,
        "planos": lista[:LIST_MAX],
        "producao": None,
    }
    if isinstance(prod, dict):
        out["producao"] = producao(prod, de, ate, now, mat, cli, {r["id"] for r in out["planos"]} if cli else set())
    return out
