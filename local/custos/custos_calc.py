"""Custo de um planejamento encaixado: material, tempo por etapa e métricas de corte. Só funções puras.

Sem modelo de máquina: nada de avanço, velocidade ou perfuração. O tempo vem do apontamento (producao.json)
ou do TP da cronoanálise; sem nenhum dos dois, a etapa fica "sem tempo".
"""

from __future__ import annotations

import datetime as _dt
import math

SEM_PRODUTO = ""


def fnum(v, default: float = 0.0) -> float:
    """Número finito vindo de arquivo do núcleo; qualquer outra coisa vira default."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return default
    return float(v)


def hkey(v):
    """Id de peça usável como chave de dict; lista/objeto vindo de arquivo estragado vira None."""
    return v if isinstance(v, (str, int)) and not isinstance(v, bool) else None


def ring_area(ring) -> float:
    s = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i][0], ring[i][1]
        x1, y1 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        s += x0 * y1 - x1 * y0
    return s / 2


def perimeter(ring) -> float:
    """Comprimento do contorno fechado. Não muda com rotação nem espelho, então vale o da peça cadastrada."""
    n = len(ring)
    return sum(math.hypot(ring[(i + 1) % n][0] - ring[i][0], ring[(i + 1) % n][1] - ring[i][1]) for i in range(n))


def clean_rings(rings) -> list:
    out = []
    for r in rings if isinstance(rings, list) else []:
        if not isinstance(r, list) or len(r) < 3:
            continue
        pts = []
        for q in r:
            if not isinstance(q, (list, tuple)) or len(q) < 2:
                pts = None
                break
            x, y = fnum(q[0], math.nan), fnum(q[1], math.nan)
            if math.isnan(x) or math.isnan(y):
                pts = None
                break
            pts.append((x, y))
        if pts:
            out.append(pts)
    return out


def part_area(part: dict, rings: list) -> float:
    a = fnum(part.get("A"), -1)
    if a >= 0:
        return a
    if not rings:
        return 0.0
    return max(0.0, abs(ring_area(rings[0])) - sum(abs(ring_area(r)) for r in rings[1:]))


def sheet_area(group: dict) -> float:
    """mm². Mesma regra do app.js (sheetArea): contorno desenhado menos recortes, senão w × h."""
    shape = group.get("shape") if isinstance(group, dict) else None
    if isinstance(shape, dict):
        outline = clean_rings([shape.get("outline")])
        if outline:
            holes = clean_rings(shape.get("holes"))
            return max(0.0, abs(ring_area(outline[0])) - sum(abs(ring_area(h)) for h in holes))
    if not isinstance(group, dict):
        return 0.0
    return max(0.0, fnum(group.get("w"))) * max(0.0, fnum(group.get("h")))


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


def sheet_order(res: dict, parts: dict) -> list:
    """[(nn, key, i)] na mesma ordem e numeração de sheetSeq() do app.js (rank do produto, grupo, chapa)."""
    rows = []
    for gi, (k, g) in enumerate(res.items()):
        sheets = g.get("sheets") if isinstance(g, dict) else None
        for i, sh in enumerate(sheets if isinstance(sheets, list) else []):
            ranks = [fnum((parts.get(hkey(q.get("id"))) or {}).get("rank"), 1e9) for q in sh if isinstance(q, dict)] \
                if isinstance(sh, list) else []
            rows.append((min([1e9] + ranks), gi, i, k))
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    w = max(2, len(str(len(rows))))
    return [(str(n + 1).zfill(w), k, i) for n, (_, _, i, k) in enumerate(rows)]


def _lista(d: dict, k: str) -> list:
    v = d.get(k)
    return v if isinstance(v, list) else []


def _share(shares: dict, value: float, out: dict) -> None:
    tot = sum(shares.values())
    if tot <= 0 or value == 0:
        return
    for p, a in shares.items():
        out[p] = out.get(p, 0.0) + value * a / tot


def calcular(plan: dict, doc: dict, cad: dict, prod, nomes: dict) -> dict:
    """plan = item de store.load()["plans"]; doc = plan_<id>.json; cad = custos.json; prod = producao.json ou None;
    nomes = {id do produto: nome}. Devolve chapas, etapas, produtos, totais e avisos. Nunca levanta com dado faltando."""
    avisos = []
    parts = {}
    for p in doc.get("parts") if isinstance(doc.get("parts"), list) else []:
        if isinstance(p, dict) and hkey(p.get("id")) is not None:
            parts[p["id"]] = p
    groups = doc.get("groups") if isinstance(doc.get("groups"), dict) else {}
    nest = doc.get("nest") if isinstance(doc.get("nest"), dict) else {}
    res = nest.get("res") if isinstance(nest.get("res"), dict) else {}
    if not res:
        avisos.append("Planejamento sem encaixe salvo.")
    precos = {r.get("key"): r for r in cad.get("precos") or [] if isinstance(r, dict) and not r.get("deletedAt")}
    taxas = {r.get("id"): fnum(r.get("valor")) for r in cad.get("horas") or [] if isinstance(r, dict) and not r.get("deletedAt")}
    refugo = min(100.0, max(0.0, fnum((cad.get("config") or {}).get("refugoPct"))))

    qtd = {}
    for it in plan.get("items") if isinstance(plan.get("items"), list) else []:
        if isinstance(it, dict) and isinstance(it.get("id"), str):
            qtd[it["id"]] = qtd.get(it["id"], 0) + max(0, int(fnum(it.get("qty"), 1)))

    chapas = []
    by_nn = {}
    area_prod = {}
    mat_prod = {}
    sem_preco = set()
    geo_cache = {}
    for nn, k, i in sheet_order(res, parts):
        sh = res[k]["sheets"][i]
        g = groups.get(k) if isinstance(groups.get(k), dict) else {}
        area = sheet_area(g)
        shares = {}
        corte = 0.0
        contornos = pecas = 0
        for q in sh if isinstance(sh, list) else []:
            if not isinstance(q, dict):
                continue
            part = parts.get(hkey(q.get("id")))
            if part is None:
                continue
            pid = id(part)
            if pid not in geo_cache:
                rings = clean_rings(part.get("rings"))
                geo_cache[pid] = (part_area(part, rings), sum(perimeter(r) for r in rings), len(rings))
            a, per, nc = geo_cache[pid]
            prd = part.get("product") if isinstance(part.get("product"), str) else SEM_PRODUTO
            shares[prd] = shares.get(prd, 0.0) + a
            corte += per
            contornos += nc
            pecas += 1
        usado = sum(shares.values())
        pr = precos.get(k)
        modo = pr.get("modo") if pr else None
        valor = fnum(pr.get("valor")) if pr else 0.0
        if pr is None:
            bruto = None
            sem_preco.add(k)
        elif modo == "m2":
            bruto = area / 1e6 * valor
        else:
            bruto = valor
        material = None
        if bruto is not None:
            sobra = max(0.0, area - usado)
            credito = bruto * (sobra / area if area > 0 else 0.0) * refugo / 100
            material = bruto - credito
            if usado > 0:
                _share(shares, material, mat_prod)
            else:   # chapa sem peça reconhecida: o custo não some do rateio
                mat_prod[SEM_PRODUTO] = mat_prod.get(SEM_PRODUTO, 0.0) + material
        for p, a in shares.items():
            area_prod[p] = area_prod.get(p, 0.0) + a
        row = {"nn": nn, "key": k, "area_m2": area / 1e6, "usado_m2": usado / 1e6,
               "aproveitamento": usado / area if area > 0 else None, "pecas": pecas,
               "modo": modo, "preco": valor if pr else None, "bruto": bruto, "material": material,
               "corte_mm": corte, "contornos": contornos}
        chapas.append(row)
        by_nn[nn] = shares
    for k in sorted(sem_preco):
        avisos.append("Sem preço para %s." % k)

    etapas_def = []
    if isinstance(prod, dict) and isinstance(prod.get("etapas"), list):
        for e in prod["etapas"]:
            if isinstance(e, dict) and isinstance(e.get("id"), str) and not e.get("deletedAt"):
                etapas_def.append({"id": e["id"], "nome": str(e.get("nome") or e["id"])[:120], "ordem": fnum(e.get("ordem"))})
        etapas_def.sort(key=lambda e: e["ordem"])
    if not etapas_def:
        etapas_def = [{"id": "corte", "nome": "Corte", "ordem": 1}]

    ops = set()
    tarefas = []
    eventos = []
    tempos = []
    if isinstance(prod, dict):
        ops = {hkey(o.get("id")) for o in _lista(prod, "ops") if isinstance(o, dict) and o.get("plan") == plan.get("id")}
        ops.discard(None)
        tarefas = [t for t in _lista(prod, "tarefas") if isinstance(t, dict) and hkey(t.get("op")) in ops]
        eventos = prod.get("eventos") if isinstance(prod.get("eventos"), list) else []
        tempos = [t for t in _lista(prod, "tempos") if isinstance(t, dict)]

    tps = tp_indice(tempos)
    ev_tarefa = {}   # eventos agrupados uma vez: tempo_real por tarefa não varre todos os eventos
    for ev in eventos:
        if isinstance(ev, dict) and hkey(ev.get("tarefa")) is not None:
            ev_tarefa.setdefault(ev["tarefa"], []).append(ev)
    etapas = []
    tempo_prod = {}   # etapa -> {produto: segundos}
    for e in etapas_def:
        eid = e["id"]
        alloc = {}
        seg = 0.0
        for t in tarefas:
            if t.get("etapa") != eid:
                continue
            s = tempo_real(ev_tarefa.get(hkey(t.get("id")), []), t.get("id"))
            if s <= 0:
                continue
            seg += s
            if isinstance(t.get("produto"), str) and t["produto"]:
                alloc[t["produto"]] = alloc.get(t["produto"], 0.0) + s
            elif hkey(t.get("chapa")) in by_nn and sum(by_nn[t["chapa"]].values()) > 0:
                _share(by_nn[t["chapa"]], s, alloc)
            elif sum(area_prod.values()) > 0:
                _share(area_prod, s, alloc)
            else:
                alloc[SEM_PRODUTO] = alloc.get(SEM_PRODUTO, 0.0) + s
        origem = "real" if seg > 0 else None
        if origem is None:
            for p, n in qtd.items():
                un = tp_de(tps, p, eid)   # cronoanálise vence; sem ela, o apontamento mais recente
                if un:
                    s = un * n
                    alloc[p] = alloc.get(p, 0.0) + s
                    seg += s
            origem = "tp" if seg > 0 else "sem_tempo"
        taxa = taxas.get(eid)
        custo = None
        if origem != "sem_tempo":
            if taxa is None:
                avisos.append("Sem custo-hora para a etapa %s." % e["nome"])
            else:
                custo = seg / 3600 * taxa
        etapas.append({"id": eid, "nome": e["nome"], "origem": origem, "horas": seg / 3600, "taxa": taxa, "custo": custo})
        tempo_prod[eid] = alloc

    ids = list(qtd) + sorted(p for p in set(area_prod) | set(mat_prod) if p not in qtd)
    for a in tempo_prod.values():
        ids += [p for p in a if p not in ids]
    produtos = []
    for p in ids:
        et = {}
        total = mat_prod.get(p, 0.0)
        for e in etapas:
            h = tempo_prod[e["id"]].get(p, 0.0) / 3600
            c = h * e["taxa"] if e["taxa"] is not None else None
            et[e["id"]] = {"horas": h, "custo": c}
            total += c or 0.0
        n = qtd.get(p, 0)
        produtos.append({"id": p, "nome": nomes.get(p) or ("Sem produto" if p == SEM_PRODUTO else p),
                         "qtd": n, "area_m2": area_prod.get(p, 0.0) / 1e6,
                         "material": mat_prod.get(p, 0.0) if p in mat_prod else None,
                         "etapas": et, "total": total, "unitario": total / n if n > 0 else None})
    mat_total = sum(c["material"] for c in chapas if c["material"] is not None)
    tempo_total = sum(e["custo"] for e in etapas if e["custo"] is not None)
    return {
        "plan": {"id": plan.get("id"), "nome": str(plan.get("name") or "")[:200]},
        "producao": isinstance(prod, dict),
        "refugoPct": refugo,
        "chapas": chapas,
        "etapas": etapas,
        "produtos": produtos,
        "totais": {"chapas": len(chapas), "material": mat_total, "tempo": tempo_total, "total": mat_total + tempo_total,
                   "corte_mm": sum(c["corte_mm"] for c in chapas), "contornos": sum(c["contornos"] for c in chapas)},
        "avisos": avisos,
    }
