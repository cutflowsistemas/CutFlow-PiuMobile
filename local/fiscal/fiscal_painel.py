"""Painel Início, créditos de IBS/CBS e resumo de NFS-e (controllers/dashboard.ts, credits.ts e nfse.ts).

Totais e extremos saem do banco; só as notas da janela do gráfico vêm para a memória (a carteira pode ter centenas de
milhares).
"""
from __future__ import annotations

import fiscal_db
import fiscal_num
import fiscal_perm
import fiscal_rules
from fiscal_db import SEV_ORDER

JANELA_DIAS = 15   # o gráfico mostra 14 dias a partir da nota mais recente; 1 de folga para o fuso do navegador
_SITUACOES = ("ok", "erro", "atencao", "cancelada")
_ENTRADAS = ("pode_creditar", "credito_em_risco", "nao_creditar")
_SAIDAS = ("correta", "corrigir", "cancelar_reemitir", "cancelada")

MAX_MESES = 24   # os mais recentes: cada mês é uma consulta
_MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
_SEM_FIM = 2 ** 62


def _cliente(req) -> tuple:
    """(consulta validada, cliente): a ordem do original, esquema antes do cliente."""
    q = fiscal_db.scope_query(req.q)
    return q, fiscal_perm.own_client(req.db, q.get("clientId"))


def _onde(client_id: str, filtro: dict) -> tuple:
    """(condições, valores) das notas do cliente sobre Document d, com o período e a direção do filtro."""
    sql, args = fiscal_db.scope_sql(filtro, "d.")
    return " AND ".join(["d.clientId = ?", *sql]), [client_id, *args]


def dashboard(req) -> dict:
    q, cliente = _cliente(req)
    # o período da consulta não vale no painel: só a direção
    onde, args = _onde(cliente["id"], {"direction": q.get("direction")})
    totais = {"audited": 0, **dict.fromkeys(_SITUACOES, 0)}
    for r in fiscal_db.rows(req.db, "SELECT status, COUNT(*) AS n FROM Document d WHERE %s GROUP BY status" % onde,
                            args):
        totais["audited"] += r["n"]
        if r["status"] in _SITUACOES:
            totais[r["status"]] = r["n"]
    extremos = fiscal_db.one(req.db, (
        "SELECT MAX(issuedAt) AS emissao, MAX(auditedAt) AS auditoria, MAX(total) AS total FROM Document d WHERE %s"
        % onde), args)
    regras = fiscal_rules.rule_map(req.db)
    maior = max(fiscal_num.from_cents(extremos["total"]), 1)
    barras = []
    if extremos["emissao"] is not None:
        janela = onde + " AND d.issuedAt >= ?"
        valores = [*args, extremos["emissao"] - JANELA_DIAS * fiscal_num.DIA_MS]
        pior = {}   # o achado mais grave de cada nota; no empate, o primeiro gravado
        for a in fiscal_db.rows(req.db, (
                "SELECT f.documentId, f.ruleCode, f.severity FROM Finding f JOIN Document d ON d.id = f.documentId"
                " WHERE %s AND f.severity IN ('erro', 'atencao') ORDER BY f.rowid" % janela), valores):
            atual = pior.get(a["documentId"])
            if atual is None or SEV_ORDER[a["severity"]] < SEV_ORDER[atual["severity"]]:
                pior[a["documentId"]] = a
        for d in fiscal_db.rows(req.db, (
                "SELECT id, number, status, issuedAt, total, direction, emitterName, emitterCnpj, recipientName,"
                " recipientCnpj FROM Document d WHERE %s ORDER BY issuedAt, id" % janela), valores):
            total = fiscal_num.from_cents(d["total"])
            regra = regras.get(pior[d["id"]]["ruleCode"]) if d["id"] in pior else None
            barras.append({
                "id": d["id"], "number": d["number"], "status": d["status"], "issuedAt": fiscal_num.iso(d["issuedAt"]),
                "total": total, "counterpart": fiscal_db.counterpart(d)["name"],
                "topFinding": None if regra is None else regra["title"],
                "weight": 3 if total > maior * 0.5 else 2 if total > maior * 0.15 else 1})
    erros = fiscal_db.rows(req.db, (
        "SELECT f.ruleCode AS code, COUNT(*) AS items FROM Finding f JOIN Document d ON d.id = f.documentId"
        " WHERE %s AND d.status != 'cancelada' AND f.severity = 'erro'"
        " GROUP BY f.ruleCode ORDER BY items DESC, f.ruleCode DESC LIMIT 4" % onde), args)
    # vereditos sempre das duas direções: os painéis de entrada e de saída aparecem lado a lado
    vereditos = {"entradas": dict.fromkeys(_ENTRADAS, 0), "saidas": dict.fromkeys(_SAIDAS, 0)}
    for r in fiscal_db.rows(req.db, (
            "SELECT direction, verdict, COUNT(*) AS n FROM Document WHERE clientId = ? GROUP BY direction, verdict"),
            (cliente["id"],)):
        lado = vereditos.get({"entrada": "entradas", "saida": "saidas"}.get(r["direction"]), {})
        if r["verdict"] in lado:
            lado[r["verdict"]] = r["n"]
    return {
        "client": {"id": cliente["id"], "name": cliente["name"]},
        "totals": totais,
        "barcode": barras,
        "topErrors": [{"code": e["code"], "title": regras[e["code"]]["title"] if e["code"] in regras else e["code"],
                       "items": e["items"]} for e in erros],
        "lastAuditAt": fiscal_num.iso(extremos["auditoria"]),
        "verdicts": vereditos}


def nfse_summary(req) -> dict:
    """Totais de serviço e ISS das NFS-e não canceladas."""
    q, cliente = _cliente(req)
    onde, args = _onde(cliente["id"], q)
    notas = fiscal_db.rows(req.db, (
        "SELECT nfse, status, direction FROM Document d WHERE %s AND model = 'NFSE' AND status != 'cancelada'"
        " ORDER BY rowid" % onde), args)
    s = {"notes": len(notas), "withError": 0, "serviceValue": 0, "issValue": 0, "issRetained": 0,
         "federalRetained": 0, "prestadas": 0, "tomadas": 0}
    for d in notas:
        s["withError"] += d["status"] == "erro"
        s["prestadas" if d["direction"] == "saida" else "tomadas"] += 1
        n = fiscal_db.safe_json(d["nfse"], None)
        if not isinstance(n, dict):
            continue

        def valor(campo):   # campo ausente = NaN (sai como null), null = 0, como na soma do JavaScript
            return fiscal_num.to_number(n[campo]) if campo in n else fiscal_num.NAN

        s["serviceValue"] += valor("serviceValue")
        s["issValue"] += valor("issValue")
        if n.get("issRetention") in ("2", "3"):
            s["issRetained"] += valor("issValue")
        s["federalRetained"] += sum(valor(c) for c in ("retPis", "retCofins", "retIrrf", "retCsll", "retCp"))
    return s


# ---------- créditos ----------

def _por_veredito(db, onde: str, args: list) -> list:
    """Notas e IBS e CBS destacados (centavos) por veredito."""
    return fiscal_db.rows(db, (
        "SELECT verdict, COUNT(*) AS n, SUM(vIbs) AS vIbs, SUM(vCbs) AS vCbs FROM Document d WHERE %s"
        " GROUP BY verdict ORDER BY verdict" % onde), args)


def _linha(chave: str, rotulo: str) -> dict:
    return {"key": chave, "label": rotulo, "notes": 0, "ibs": 0, "cbs": 0, "pode": 0, "risco": 0, "nao": 0}


def _somar(linha: dict, r: dict) -> None:
    """Soma um grupo na linha da tela, repartindo as notas pelo veredito de entrada."""
    linha["notes"] += r["n"]
    linha["ibs"] += fiscal_num.from_cents(r["vIbs"])
    linha["cbs"] += fiscal_num.from_cents(r["vCbs"])
    coluna = dict(zip(_ENTRADAS, ("pode", "risco", "nao"))).get(r["verdict"])
    if coluna:
        linha[coluna] += r["n"]


def _centavos(v: float) -> float:
    return fiscal_num.js_round(v * 100) / 100


def _inicio_do_mes(indice: int) -> int:
    """Meia-noite de Brasília do dia 1º do mês de número ano*12 + (mês - 1)."""
    ms = fiscal_num.day_start("%04d-%02d-01" % (indice // 12, indice % 12 + 1))
    return _SEM_FIM if ms is None else ms   # depois de dezembro de 9999


def _indice_do_mes(ms: int) -> int:
    """O mês do calendário de Brasília em que cai o instante, como ano*12 + (mês - 1)."""
    dia = fiscal_num.iso(ms + fiscal_num.TZ_MS)
    return int(dia[:4]) * 12 + int(dia[5:7]) - 1


def _por_fornecedor(db, onde: str, args: list) -> list:
    linhas = {}
    for r in fiscal_db.rows(db, (
            "SELECT emitterCnpj, emitterName, verdict, COUNT(*) AS n, SUM(vIbs) AS vIbs, SUM(vCbs) AS vCbs"
            " FROM Document d WHERE %s AND verdict != ''"   # sem auditoria não há como dizer se o crédito vale
            " GROUP BY emitterCnpj, emitterName, verdict ORDER BY emitterCnpj, emitterName, verdict" % onde), args):
        cnpj = r["emitterCnpj"]
        if cnpj not in linhas:
            linhas[cnpj] = _linha(cnpj, r["emitterName"])
        _somar(linhas[cnpj], r)
    return sorted(linhas.values(), key=lambda x: -(x["ibs"] + x["cbs"]))


def _por_mes(db, onde: str, args: list) -> list:
    """Meses do calendário de Brasília, do mais recente para o mais antigo; mês sem nota auditada não aparece."""
    faixa = fiscal_db.one(db, "SELECT MIN(issuedAt) AS de, MAX(issuedAt) AS ate FROM Document d WHERE " + onde, args)
    if faixa["de"] is None:
        return []
    primeiro, ultimo = _indice_do_mes(faixa["de"]), _indice_do_mes(faixa["ate"])
    linhas = []
    for mes in range(ultimo, max(primeiro, ultimo - MAX_MESES + 1) - 1, -1):
        ano, m = divmod(mes, 12)
        linha = _linha("%04d-%02d" % (ano, m + 1), "%s/%d" % (_MESES[m], ano))
        for r in _por_veredito(db, onde + " AND d.issuedAt >= ? AND d.issuedAt < ?",
                               [*args, _inicio_do_mes(mes), _inicio_do_mes(mes + 1)]):
            if r["verdict"] != "":
                _somar(linha, r)
        if linha["notes"]:
            linhas.append(linha)
    return linhas


def credits(req) -> dict:
    """IBS e CBS destacados nas notas de ENTRADA, repartidos pelo veredito já calculado. Só soma o que está gravado."""
    # "direction" não faz parte da consulta desta rota: o que vier é ignorado
    q = fiscal_db.scope_query({k: v for k, v in req.q.items() if k != "direction"})
    grupo = fiscal_db.enum_query(req.q, "group", ("forn", "mes"), "forn")
    cliente = fiscal_perm.own_client(req.db, q.get("clientId"))
    onde, args = _onde(cliente["id"], {**q, "direction": "entrada"})
    vereditos = {r["verdict"]: r for r in _por_veredito(req.db, onde, args)}

    def soma(v):
        r = vereditos.get(v)
        return _centavos(fiscal_num.from_cents(r["vIbs"]) + fiscal_num.from_cents(r["vCbs"])) if r else 0

    linhas = (_por_fornecedor if grupo == "forn" else _por_mes)(req.db, onde, args)
    for linha in linhas:
        linha["ibs"], linha["cbs"] = _centavos(linha["ibs"]), _centavos(linha["cbs"])
    return {
        "totals": {"pode": soma("pode_creditar"), "risco": soma("credito_em_risco"), "nao": soma("nao_creditar")},
        "notAudited": vereditos[""]["n"] if "" in vereditos else 0,
        "group": grupo,
        "rows": linhas}
