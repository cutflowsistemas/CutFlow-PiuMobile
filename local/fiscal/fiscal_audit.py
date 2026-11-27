"""Auditoria: rodar as regras sobre uma nota ou sobre as notas de um cliente (services/audit.ts) e as rotas da tela
Auditoria (controllers/audit.ts, menos a exportação)."""
from __future__ import annotations

from functools import partial

import fiscal_catalog
import fiscal_db
import fiscal_jobs
import fiscal_nfe
import fiscal_num
import fiscal_perm
import fiscal_rules
from fiscal_db import SEV_ORDER, ApiError

JA_RODANDO = "Já existe uma auditoria rodando para este cliente. Aguarde terminar."
_AMOSTRAS = 8


def client_context(db, client_id: str) -> dict:
    """ClientContext do motor: raiz do CNPJ e município do cadastro."""
    c = fiscal_db.one(db, "SELECT cnpj, cityCode, city FROM Client WHERE id = ?", (client_id,))
    if c is None:
        raise fiscal_db.not_found()
    return {"cnpjRoot": c["cnpj"][:8], "cityCode": c["cityCode"], "city": c["city"]}


def audit_stored_document(db, doc_id: str, rules=None, ctx=None, lidos=None):
    """Audita uma nota já gravada: relê o XML, roda as regras e grava os achados. A direção é a guardada.
    Devolve o status, ou None se o XML guardado não é de documento. lidos: {xml: já lido}, para quem leu antes, fora da
    trava; o texto é a chave, então um XML que mudou desde a leitura é lido de novo."""
    with fiscal_db.tx(db):   # ninguém troca os itens entre a leitura e a gravação dos achados
        doc = fiscal_db.one(db, "SELECT id, clientId, xml, direction, cancelled FROM Document WHERE id = ?", (doc_id,))
        if doc is None:
            raise fiscal_db.not_found()
        if rules is None:
            rules = fiscal_rules.active_rules(db)
        if ctx is None:
            ctx = client_context(db, doc["clientId"])
        parsed = (lidos or {}).get(doc["xml"]) or fiscal_nfe.parse_fiscal_xml(doc["xml"])
        if parsed["kind"] != "documento":
            return None
        return audit_parsed_document(db, doc, parsed, rules, ctx)


def audit_parsed_document(db, doc: dict, parsed: dict, rules: list, ctx: dict) -> str:
    """Audita uma nota gravada cujo XML já foi lido (o caminho da importação). doc: id, direction e cancelled."""
    resultado = fiscal_rules.audit_document(parsed, rules, ctx, cancelled=bool(doc["cancelled"]))
    achados, status = resultado["findings"], resultado["status"]
    veredito = fiscal_rules.verdict_for(doc["direction"], status, achados, rules)
    with fiscal_db.tx(db):
        itens = {r["n"]: r["id"] for r in fiscal_db.rows(
            db, "SELECT id, n FROM DocumentItem WHERE documentId = ?", (doc["id"],))}
        db.execute("DELETE FROM Finding WHERE documentId = ?", (doc["id"],))
        for f in achados:
            fiscal_db.insert(db, "Finding", {
                "documentId": doc["id"], "itemId": itens.get(f["itemN"]) if f["itemN"] else None,
                **{k: f[k] for k in ("ruleCode", "field", "kind", "severity", "observed", "expected")}})
        fiscal_db.update(db, "Document", doc["id"],
                         {"status": status, "verdict": veredito, "auditedAt": fiscal_db.now_ms()})
    return status


# ---------- rodada de auditoria ----------

def _run_dto(r: dict) -> dict:
    return {"id": r["id"], "clientId": r["clientId"], "status": r["status"], "total": r["total"],
            "processed": r["processed"], "startedAt": fiscal_num.iso(r["startedAt"]),
            "finishedAt": fiscal_num.iso(r["finishedAt"])}


def _guardado(db, ids: list) -> list:
    """O XML da primeira nota da lista, numa lista (vazia se a lista acabou ou a nota sumiu)."""
    return [r[0] for doc_id in ids[:1] for r in db.execute("SELECT xml FROM Document WHERE id = ?", (doc_id,))]


def _rodar(gen, run_id: str, client_id: str, ids: list) -> None:
    aberta = partial(fiscal_jobs.session, gen, "AuditRun", run_id, "RODANDO")
    feitas = 0
    try:
        with aberta() as db:
            rules = fiscal_rules.active_rules(db)
            ctx = client_context(db, client_id)
            proximo = _guardado(db, ids)
        for posicao, doc_id in enumerate(ids, 1):
            lidos = {x: fiscal_nfe.parse_fiscal_xml(x) for x in proximo}   # ler é lento: fora da trava
            with aberta() as db:
                audit_stored_document(db, doc_id, rules, ctx, lidos)
                feitas += 1
                if feitas % 10 == 0 or feitas == len(ids):
                    fiscal_db.update(db, "AuditRun", run_id, {"processed": feitas})
                proximo = _guardado(db, ids[posicao:])
            if feitas % 10 == 0:
                fiscal_jobs.bump()
        with aberta() as db:
            fiscal_db.update(db, "AuditRun", run_id,
                             {"status": "CONCLUIDA", "processed": feitas, "finishedAt": fiscal_db.now_ms()})
    except fiscal_jobs.Stale:
        pass   # banco restaurado ou rodada apagada: não há onde gravar
    except Exception:
        fiscal_db.LOG.exception("fiscal: a auditoria %s falhou", run_id)
        try:
            with aberta() as db:
                fiscal_db.update(db, "AuditRun", run_id, {"status": "ERRO"})
        except fiscal_jobs.Stale:
            pass
    finally:
        fiscal_jobs.bump(force=True)


def run_client_audit(db, client_id: str, de_ms=None, ate_ms=None) -> dict:
    """Cria a rodada com as notas do cliente (opcionalmente de um período) e audita em segundo plano."""
    gen = fiscal_jobs.generation()
    condicoes, valores = ["clientId = ?"], [client_id]
    for valor, condicao in ((de_ms, "issuedAt >= ?"), (ate_ms, "issuedAt <= ?")):
        if valor is not None:
            condicoes.append(condicao)
            valores.append(valor)
    with fiscal_db.tx(db):   # conferir e criar juntos: de duas chamadas ao mesmo tempo, só uma entra
        if fiscal_db.one(db, "SELECT id FROM AuditRun WHERE clientId = ? AND status = 'RODANDO'", (client_id,)):
            raise ApiError(409, JA_RODANDO)
        ids = [r["id"] for r in fiscal_db.rows(
            db, "SELECT id FROM Document WHERE %s ORDER BY rowid" % " AND ".join(condicoes), valores)]
        run_id = fiscal_db.insert(db, "AuditRun", {"clientId": client_id, "total": len(ids)})
        rodada = fiscal_db.one(db, "SELECT * FROM AuditRun WHERE id = ?", (run_id,))
    fiscal_jobs.start(partial(_rodar, gen, run_id, client_id, ids))
    return _run_dto(rodada)


# ---------- rotas ----------

def _achados_do_cliente(req) -> tuple:
    """(consulta, cliente, condições, valores) sobre Document d, sem as canceladas."""
    q = fiscal_db.scope_query(req.q)
    cliente = fiscal_perm.own_client(req.db, q.get("clientId"))
    condicoes, valores = fiscal_db.scope_sql(q, "d.")
    return q, cliente, ["d.clientId = ?", "d.status <> 'cancelada'", *condicoes], [cliente["id"], *valores]


def rule_groups(req) -> list:
    """Achados por regra: itens, notas distintas e algumas de amostra; a severidade do grupo é a mais grave."""
    _, _, condicoes, valores = _achados_do_cliente(req)
    linhas = fiscal_db.rows(req.db, (
        "SELECT f.ruleCode, f.severity, f.documentId, d.number, COUNT(*) AS n FROM Finding f"
        " JOIN Document d ON d.id = f.documentId WHERE f.severity <> 'ok' AND %s"
        " GROUP BY f.ruleCode, f.severity, f.documentId ORDER BY f.ruleCode, f.severity, f.documentId")
        % " AND ".join(condicoes), valores)
    regras = fiscal_rules.rule_map(req.db)
    grupos, numeros = {}, {}
    for f in linhas:
        r = regras.get(f["ruleCode"])
        if r is None:
            continue
        g = grupos.get(f["ruleCode"])
        if g is None:
            g = grupos[f["ruleCode"]] = {"code": r["code"], "title": r["title"], "severity": f["severity"],
                                         "description": r["description"], "fixTag": r["fixTag"], "items": 0,
                                         "docs": {}}
        if SEV_ORDER.get(f["severity"], 9) < SEV_ORDER.get(g["severity"], 9):
            g["severity"] = f["severity"]
        g["items"] += f["n"]
        g["docs"][f["documentId"]] = None   # conjunto que guarda a ordem
        numeros[f["documentId"]] = f["number"]
    saida = []
    for g in grupos.values():
        notas = list(g.pop("docs"))
        if g["fixTag"] and "{esperado}" in g["fixTag"]:
            esperado = fiscal_catalog.CCLASS_REMESSA if g["code"] == "cfop-cclasstrib-remessa" else "…"
            g["fixTag"] = g["fixTag"].replace("{esperado}", esperado, 1)
        saida.append({**g, "notes": len(notas),
                      "sampleNotes": [{"id": i, "number": numeros[i]} for i in notas[:_AMOSTRAS]]})
    return sorted(saida, key=lambda g: (SEV_ORDER.get(g["severity"], 9), -g["items"]))


def supplier_groups(req) -> list:
    """Entradas agrupadas por fornecedor (emitente); saídas, por cliente (destinatário). Sem direção, só entradas."""
    q = fiscal_db.scope_query(req.q)
    cliente = fiscal_perm.own_client(req.db, q.get("clientId"))
    condicoes, valores = fiscal_db.scope_sql({k: v for k, v in q.items() if k != "direction"})
    onde = " AND ".join(["clientId = ?", "status <> 'cancelada'", "direction = ?", *condicoes])
    direcao = q.get("direction")
    lados = [("entrada", "emitter")] if direcao != "saida" else []
    if direcao in ("saida", "all"):
        lados.append(("saida", "recipient"))
    grupos = {}
    for lado, parte in lados:
        for r in fiscal_db.rows(req.db, (
                "SELECT {p}Cnpj AS cnpj, {p}Name AS name, status, COUNT(*) AS n FROM Document WHERE {onde}"
                " GROUP BY {p}Cnpj, {p}Name, status ORDER BY {p}Cnpj, {p}Name, status").format(p=parte, onde=onde),
                [cliente["id"], lado, *valores]):
            g = grupos.setdefault(r["cnpj"], {"cnpj": r["cnpj"], "name": r["name"], "notes": 0, "withError": 0,
                                              "withAttention": 0})
            g["notes"] += r["n"]
            if r["status"] == "erro":
                g["withError"] += r["n"]
            if r["status"] == "atencao":
                g["withAttention"] += r["n"]
    return sorted(grupos.values(), key=lambda g: (-g["withError"], -g["notes"]))


def run_audit(req) -> dict:
    b = req.b
    if not isinstance(b, dict) or not isinstance(b.get("clientId"), str) \
            or any(not isinstance(b[k], str) for k in ("from", "to") if k in b):
        raise fiscal_db.invalid()
    cliente = fiscal_perm.own_client(req.db, b["clientId"])
    return run_client_audit(req.db, cliente["id"], *fiscal_db.period(b))


def get_run(req) -> dict:
    r = fiscal_db.one(req.db, "SELECT * FROM AuditRun WHERE id = ?", (req.params["id"],))
    if r is None:
        raise fiscal_db.not_found()
    return _run_dto(r)
