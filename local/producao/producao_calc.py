"""Cálculos da produção: tempo real do apontamento, cronoanálise e o desenho de uma chapa. Sem E/S."""

from __future__ import annotations

import datetime as _dt
import math
import re
import statistics

Z95 = 1.96   # 95% de confiança
ERRO = 0.05  # erro relativo aceito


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


def crono(ciclos: list, ritmo: float, tol: float) -> dict:
    """Média, desvio (amostral), ciclos recomendados n=(z·s/(e·x̄))², TN=x̄×ritmo, TP=TN×(1+tol)."""
    media = statistics.fmean(ciclos)
    desvio = statistics.stdev(ciclos) if len(ciclos) > 1 else 0.0
    n = math.ceil((Z95 * desvio / (ERRO * media)) ** 2) if media > 0 else 0
    tn = media * ritmo
    return {"media": media, "desvio": desvio, "n": n, "ciclos": len(ciclos),
            "tn": tn, "tp": tn * (1 + tol)}


def eficiencia(tp_s: float, qtd: float, real_s: float):
    """TP × quantidade ÷ tempo real. None sem tempo real."""
    if not real_s or real_s <= 0 or not tp_s:
        return None
    return tp_s * qtd / real_s


# ---------- encaixe de uma chapa (tela do operador) ----------

PALETA = ("#38bdf8", "#a78bfa", "#34d399", "#fbbf24", "#fb7185", "#f472b6", "#22d3ee", "#a3e635")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class GrandeDemais(ValueError):
    pass


def _fnum(v, default: float = 0.0) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return default
    return float(v)


def _hkey(v):
    return v if isinstance(v, (str, int)) and not isinstance(v, bool) else None


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def sheet_order(res: dict, parts: dict) -> list:
    """[(nn, key, i)] na ordem e numeração de sheetSeq() do app.js (rank do produto, grupo, chapa).
    shortcut: cópia de custos_calc.sheet_order (contrato entre módulos); unificar se a regra mudar."""
    rows = []
    for gi, (k, g) in enumerate(res.items()):
        sheets = g.get("sheets") if isinstance(g, dict) else None
        for i, sh in enumerate(sheets if isinstance(sheets, list) else []):
            ranks = [_fnum((parts.get(_hkey(q.get("id"))) or {}).get("rank"), 1e9) for q in sh if isinstance(q, dict)] \
                if isinstance(sh, list) else []
            rows.append((min([1e9] + ranks), gi, i, k))
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    w = max(2, len(str(len(rows))))
    return [(str(n + 1).zfill(w), k, i) for n, (_, _, i, k) in enumerate(rows)]


def _rings(rings) -> list:
    out = []
    for r in rings if isinstance(rings, list) else []:
        if not isinstance(r, list) or len(r) < 3:
            continue
        pts = [(_fnum(q[0], math.nan), _fnum(q[1], math.nan)) for q in r if isinstance(q, (list, tuple)) and len(q) >= 2]
        if len(pts) == len(r) and not any(math.isnan(x) or math.isnan(y) for x, y in pts):
            out.append(pts)
    return out


def _area(ring) -> float:
    n = len(ring)
    return sum(ring[i][0] * ring[(i + 1) % n][1] - ring[(i + 1) % n][0] * ring[i][1] for i in range(n)) / 2


def _r1(ring, dx=0.0, dy=0.0) -> list:
    return [[round(x + dx, 1), round(y + dy, 1)] for x, y in ring]


def _natural(s: str) -> list:
    # posições pares sempre texto, ímpares sempre número: a comparação nunca mistura tipos
    return [int(t) if i % 2 else t for i, t in enumerate(re.split(r"(\d+)", s.casefold()))]


def chapa(doc: dict, nn: str, key: str, nomes: dict, max_pecas: int, max_pontos: int):
    """doc = plan_<id>.json; nomes = {id do produto: nome}. Devolve a chapa `nn` do grupo `key` pronta para
    desenhar (coordenadas da chapa, mm, Y para cima) ou None se o encaixe salvo não tem essa chapa.
    Levanta GrandeDemais acima dos limites."""
    import nest   # raiz do projeto no sys.path (server.py); só math/os/random/time no import
    lista = [p for p in doc.get("parts") or [] if isinstance(p, dict) and _hkey(p.get("id")) is not None]
    parts = {p["id"]: p for p in lista}
    snest = _dict(doc.get("nest"))
    res = _dict(snest.get("res"))
    hit = next(((k, i) for n, k, i in sheet_order(res, parts) if n == nn and k[:120] == key), None) if res else None
    if hit is None:
        return None
    snap = _dict(snest.get("snap"))
    k, i = hit
    g = _dict(_dict(snap.get("groups")).get(k)) or _dict(_dict(doc.get("groups")).get(k))
    placed = [(q, parts[_hkey(q.get("id"))]) for q in res[k]["sheets"][i]
              if isinstance(q, dict) and _hkey(q.get("id")) in parts]
    if len(placed) > max_pecas:
        raise GrandeDemais()
    geo = {}
    for _, p in placed:
        if p["id"] not in geo:
            geo[p["id"]] = _rings(p.get("rings"))
    if sum(len(r) for _, p in placed for r in geo[p["id"]]) > max_pontos:
        raise GrandeDemais()
    cores = {}
    for p in lista:   # paleta por tipo de peça, na ordem da lista: igual em todas as chapas do plano
        cores.setdefault(p["id"], PALETA[len(cores) % len(PALETA)])
    pecas = []
    for q, p in placed:
        rings = geo[p["id"]]
        if not rings:
            continue
        x, y = _fnum(q.get("x")), _fnum(q.get("y"))
        out, _, _ = nest.transform(rings, _fnum(q.get("a")), bool(q.get("mi")))
        nome = str(p.get("name") or "")[:200]
        pid = p.get("product") or ""
        pecas.append({"x": round(x, 1), "y": round(y, 1), "full": nome, "a": _fnum(p.get("A"), -1), "src": rings,
                      "nome": nome.split(" · ", 1)[1] if " · " in nome else nome,
                      "produto": nomes.get(pid) or nome.split(" · ", 1)[0],
                      "cor": p.get("color") if isinstance(p.get("color"), str) and HEX_RE.match(p["color"]) else cores.get(p["id"], PALETA[0]),
                      "rings": [_r1(r, x, y) for r in out]})
    pecas.sort(key=lambda c: (c["x"], c["y"]))
    usada = 0.0
    legenda = {}
    for n, c in enumerate(pecas, 1):
        a = c.pop("a")
        src = c.pop("src")
        usada += a if a >= 0 else max(0.0, abs(_area(src[0])) - sum(abs(_area(h)) for h in src[1:]))
        leg = legenda.setdefault(c.pop("full"), {"qtd": 0, "cor": c["cor"], "produto": c["produto"], "peca": c["nome"],
                                                 "nums": [], "g": len(legenda)})
        leg["qtd"] += 1
        leg["nums"].append(n)
        c["g"] = leg["g"]   # índice da linha da legenda: destacar o grupo sem adivinhar pelo nome
        del c["x"], c["y"]
        c["n"] = n
    # produto na ordem em que aparece; dentro dele, peça em ordem natural ("POL 2" antes de "POL 10")
    prim = {}
    for v in legenda.values():
        prim.setdefault(v["produto"], len(prim))
    ordem = sorted(legenda.items(), key=lambda kv: (prim[kv[1]["produto"]], _natural(kv[1]["peca"]), _natural(kv[0])))
    novo = {v["g"]: i for i, (_, v) in enumerate(ordem)}
    for c in pecas:
        c["g"] = novo[c["g"]]
    shape = _dict(g.get("shape"))
    outline = _rings([shape.get("outline")])
    holes = _rings(shape.get("holes")) if outline else []
    w, h = max(0.0, _fnum(g.get("w"))), max(0.0, _fnum(g.get("h")))
    area = max(0.0, abs(_area(outline[0])) - sum(abs(_area(r)) for r in holes)) if outline else w * h
    mar = _fnum(_dict(g.get("used")).get("mar"), _fnum(_dict(snap.get("opt")).get("mar"), _fnum(g.get("mar"))))
    return {"nn": nn, "key": k, "w": w, "h": h, "mar": mar,
            "shape": {"outline": _r1(outline[0]), "holes": [_r1(r) for r in holes]} if outline else None,
            "aproveitamento": round(min(1.0, usada / area), 4) if area > 0 else 0.0,
            "total": len(pecas), "pecas": pecas,
            "legenda": [{"nome": k, "qtd": v["qtd"], "cor": v["cor"], "produto": v["produto"], "peca": v["peca"], "nums": v["nums"]}
                        for k, v in ordem]}  # pecas[].g = índice aqui
