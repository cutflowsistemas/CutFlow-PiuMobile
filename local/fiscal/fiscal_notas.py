"""Lista e detalhe das notas (controllers/notes.ts, services/note.ts e as consultas de models/document.ts)."""
from __future__ import annotations

import re

import fiscal_acoes
import fiscal_db
import fiscal_num
import fiscal_perm
import fiscal_rules
from fiscal_db import SEV_ORDER, ApiError

SEM_NOTA = "Nota não encontrada."

STATUS = ("all", "problemas", "ok", "erro", "atencao", "cancelada", "pendente")   # "problemas" = erro + atencao
VERDICTS = ("pode_creditar", "credito_em_risco", "nao_creditar", "correta", "corrigir", "cancelar_reemitir",
            "cancelada")
MODELS = ("55", "65", "57", "NFSE")
SORTS = ("issuedAt", "total", "status", "emitterName")   # "number" fica de fora: é texto
_CFOP_RE = re.compile(r"[0-9]{4}")
_SUBSTITUTO_RE = re.compile("[\ud800-\udfff]")

# colunas da linha da lista: o XML fica no banco
_COLUNAS = ("id", "number", "series", "model", "key", "direction", "issuedAt", "emitterName", "emitterCnpj",
            "recipientName", "recipientCnpj", "total", "status", "verdict", "nfse")


def _texto(q: dict, nome: str, maximo: int):
    """z.string().max(n).optional(): o zod 4 do original conta caracteres. Meio par substituto não vai ao banco."""
    if nome not in q:
        return None
    v = q[nome]
    if not isinstance(v, str) or len(v) > maximo or _SUBSTITUTO_RE.search(v):
        raise fiscal_db.invalid()
    return v


def _consulta(q: dict) -> dict:
    """ListNotesQuery: aqui o clientId é obrigatório. Qualquer valor fora do formato é 400."""
    f = fiscal_db.scope_query(q)
    if "clientId" not in f:
        raise fiscal_db.invalid()
    f["status"] = fiscal_db.enum_query(q, "status", STATUS)
    f["q"] = _texto(q, "q", 200)
    f["page"] = fiscal_db.int_query(q, "page", 0, 0, 100_000)
    f["size"] = fiscal_db.int_query(q, "size", 12, 1, 100)
    f["supplier"] = _texto(q, "supplier", 20)
    f["verdict"] = fiscal_db.enum_query(q, "verdict", VERDICTS)
    f["model"] = fiscal_db.enum_query(q, "model", MODELS)
    f["cfop"] = _texto(q, "cfop", 4)
    if f["cfop"] is not None and not _CFOP_RE.fullmatch(f["cfop"]):
        raise fiscal_db.invalid()
    f["sort"] = fiscal_db.enum_query(q, "sort", SORTS, "issuedAt")
    f["order"] = fiscal_db.enum_query(q, "order", ("asc", "desc"), "desc")
    return f


def _filtro(f: dict, client_id: str) -> tuple:
    """(condições unidas por AND, valores) sobre Document d."""
    sql, args = fiscal_db.scope_sql(f, "d.")
    sql.insert(0, "d.clientId = ?")
    args.insert(0, client_id)
    com_cfop = "EXISTS (SELECT 1 FROM DocumentItem i WHERE i.documentId = d.id AND i.cfop = ?)"
    if f["status"] == "problemas":
        sql.append("d.status IN ('erro', 'atencao')")
    elif f["status"] not in (None, "all"):
        sql.append("d.status = ?")
        args.append(f["status"])
    for campo in ("verdict", "model"):
        if f[campo]:
            sql.append("d.%s = ?" % campo)
            args.append(f[campo])
    if f["supplier"]:   # fornecedor (entrada) ou cliente (saída)
        sql.append("(d.emitterCnpj = ? OR d.recipientCnpj = ?)")
        args += [f["supplier"]] * 2
    if f["cfop"]:       # algum item da nota tem este CFOP
        sql.append(com_cfop)
        args.append(f["cfop"])
    texto = (f["q"] or "").strip(fiscal_num._JS_ESPACOS)
    if texto:
        # o "contains" do Prisma no SQLite não escapa: "%" e "_" digitados valem como curingas, como no original
        partes = ["d.%s LIKE ?" % c for c in ("number", "emitterName", "recipientName", "key")]
        sql.append("(%s OR %s)" % (" OR ".join(partes), com_cfop))
        args += ["%" + texto + "%"] * len(partes) + [texto]
    return " AND ".join(sql), args


def _titulo(regras: dict, code: str) -> str:
    r = regras.get(code)
    return code if r is None else r["title"]


def _linha(d: dict, cfop: str, achados: list) -> dict:
    """NoteRowDTO; d com o total em reais."""
    outra = fiscal_db.counterpart(d)
    return {
        "id": d["id"], "number": d["number"], "series": d["series"], "model": d["model"], "key": d["key"],
        "direction": d["direction"], "issuedAt": fiscal_num.iso(d["issuedAt"]), "counterpart": outra["name"],
        "counterpartCnpj": outra["cnpj"], "cfop": cfop, "total": d["total"], "status": d["status"],
        "verdict": d["verdict"], "findings": achados, "service": fiscal_db.service_summary(d["nfse"])}


def list_notes(req) -> dict:
    f = _consulta(req.q)
    cliente = fiscal_perm.own_client(req.db, f["clientId"])
    onde, args = _filtro(f, cliente["id"])
    total = req.db.execute("SELECT COUNT(*) FROM Document d WHERE " + onde, args).fetchone()[0]
    # o id desempata: sem ele, notas com a mesma data podem repetir ou sumir de uma página para outra
    notas = fiscal_db.rows(req.db, (
        "SELECT %s, (SELECT cfop FROM DocumentItem WHERE documentId = d.id ORDER BY n, rowid LIMIT 1) AS cfop"
        " FROM Document d WHERE %s ORDER BY d.%s %s, d.id LIMIT ? OFFSET ?"
        % (", ".join("d." + c for c in _COLUNAS), onde, f["sort"], f["order"])),
        [*args, f["size"], f["page"] * f["size"]])
    achados = {d["id"]: [] for d in notas}
    for a in fiscal_db.rows(req.db, (
            "SELECT documentId, ruleCode, severity FROM Finding WHERE documentId IN (%s)"
            " AND severity IN ('erro', 'atencao', 'a_verificar') ORDER BY rowid" % ", ".join("?" * len(achados))),
            list(achados)):
        achados[a["documentId"]].append(a)
    regras = fiscal_rules.rule_map(req.db)
    linhas = []
    for d in notas:
        por_regra = {}
        # um por regra: fica na posição do mais grave, com a gravidade do último (como o Map do original)
        for a in sorted(achados[d["id"]], key=lambda a: SEV_ORDER[a["severity"]]):
            por_regra[a["ruleCode"]] = {"rule": a["ruleCode"], "title": _titulo(regras, a["ruleCode"]),
                                        "severity": a["severity"]}
        d = fiscal_num.from_db(d, ("total",))
        linhas.append(_linha(d, d["cfop"] or "", list(por_regra.values())))
    return {"total": total, "rows": linhas}


def load_note(db, note_id: str):
    """Nota com itens e verificações apresentadas: {"doc", "checks"} (CONTRATO, seção 7), ou None. Os "ok" repetidos
    da mesma regra (um por item) viram uma linha só."""
    doc = fiscal_db.one(db, "SELECT * FROM Document WHERE id = ?", (note_id,))
    if doc is None:
        return None
    doc = fiscal_num.from_db(doc, fiscal_num.DOC_MONEY)
    doc["cancelled"] = bool(doc["cancelled"])
    doc["items"] = [
        {**fiscal_num.from_db(i, fiscal_num.ITEM_MONEY), "hasIbsCbs": bool(i["hasIbsCbs"])}
        for i in fiscal_db.rows(db, "SELECT * FROM DocumentItem WHERE documentId = ? ORDER BY n, rowid", (note_id,))]
    doc["findings"] = fiscal_db.rows(db, "SELECT * FROM Finding WHERE documentId = ? ORDER BY rowid", (note_id,))
    regras = fiscal_rules.rule_map(db)
    itens = {i["id"]: i for i in doc["items"]}
    todas = [fiscal_acoes.present_finding(a, regras.get(a["ruleCode"]), itens.get(a["itemId"]), doc)
             for a in doc["findings"]]
    todas.sort(key=lambda c: (SEV_ORDER[c["severity"]], c["itemNumber"] or 0))
    vistas, checks = set(), []
    for c in todas:
        if c["severity"] == "ok":
            if c["ruleCode"] in vistas:
                continue
            vistas.add(c["ruleCode"])
        checks.append(c)
    return {"doc": doc, "checks": checks}


_ITEM = ("n", "code", "description", "ncm", "cfop", "qty", "unitValue", "total", "cstIcms", "vIcms", "cstIbsCbs",
         "cClassTrib", "vIbs", "vCbs")


def get_note(req) -> dict:
    nota = load_note(req.db, req.params["id"])
    if nota is None:
        raise ApiError(404, SEM_NOTA)
    d, checks = nota["doc"], nota["checks"]
    cfop = d["items"][0]["cfop"] if d["items"] else ""
    achados = [{"rule": c["ruleCode"], "title": c["title"], "severity": c["severity"]}
               for c in checks if c["severity"] != "ok"]
    cce = any(c["severity"] == "erro" and c["action"] == "cancelar_reemitir" for c in checks)
    return {
        **_linha(d, cfop, achados),
        "emitter": {"name": d["emitterName"], "cnpj": d["emitterCnpj"], "city": d["emitterCity"],
                    "uf": d["emitterUf"], "crt": d["emitterCrt"]},
        "recipient": {"name": d["recipientName"], "cnpj": d["recipientCnpj"], "city": d["recipientCity"],
                      "uf": d["recipientUf"]},
        "natureOfOperation": d["natOp"], "protocol": d["protocol"],
        "items": [{c: i[c] for c in _ITEM} for i in d["items"]],
        "taxes": {c: d[c] for c in ("vBc", "vIcms", "vPis", "vCofins", "vIbs", "vCbs")},
        "checks": checks,
        "nfse": fiscal_db.safe_json(d["nfse"], None),
        "supplierMessage": fiscal_acoes.supplier_message(d, checks, fiscal_acoes.CCE_EXPLICACAO),
        "cceNote": fiscal_acoes.CCE_EXPLICACAO if cce else None}
