"""SPED Fiscal (EFD ICMS/IPI) x notas importadas (services/sped/* e controllers/sped.ts do original).

Lê o cabeçalho (0000) e as notas (C100) de NF-e e NFC-e, cruza pela chave de acesso e guarda as divergências.
Só leitura sobre as notas: nada nelas é alterado.
"""
from __future__ import annotations

import math
import re
from contextlib import nullcontext
from functools import partial

import fiscal_db
import fiscal_num
import fiscal_perm
from fiscal_db import ApiError

# cancelado, denegado ou inutilizado
SIT_SEM_EFEITO = frozenset(("02", "03", "04", "05"))
MAX_STORED_DIVERGENCES = 10_000   # a contagem total fica em SpedFile.divergenceCount
KINDS = ("sem_xml", "fora_do_sped", "valor", "icms", "situacao", "operacao")
MAX_LISTED = 24

NOT_FOUND = "SPED não encontrado."
BAD_HEADER = "SPED com cabecalho (registro 0000) invalido: confira as datas e o CNPJ."
NO_HEADER = "O arquivo não parece um SPED Fiscal: falta o registro 0000."

# [0-9] e não \d: no JavaScript do original só os dígitos ASCII contam
_DATA_RE = re.compile(r"[0-9]{8}")
_NAO_DIGITO_RE = re.compile(r"[^0-9]")
_LINHA_RE = re.compile(r"\r?\n")


def _dia(ddmmaaaa: str):
    if not _DATA_RE.fullmatch(ddmmaaaa):
        return None
    return fiscal_num.day_start("%s-%s-%s" % (ddmmaaaa[4:], ddmmaaaa[2:4], ddmmaaaa[:2]))


def centavos(v):
    """"1234,56" -> 123456 centavos; vazio ou ilegível vale 0. O zero negativo do Math.round se mantém ("-0,00")."""
    n = fiscal_num.to_number((v or "").replace(",", ".", 1))
    if not math.isfinite(n):
        return 0
    cents = fiscal_num.js_round(n * 100)
    return -0.0 if cents == 0 and math.copysign(1.0, n) < 0 else cents


def decode_sped(data: bytes) -> str:
    """O SPED costuma vir em ISO-8859-1; UTF-8 válido (com ou sem BOM) vale como está."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def parse_sped(texto: str) -> dict:
    """SpedParsed; ValueError com a mensagem do original quando falta ou está quebrado o 0000."""
    header = None
    entries = []
    ignored = 0
    for numero, linha in enumerate(_LINHA_RE.split(texto), 1):
        if len(linha) < 6 or linha[0] != "|":
            continue
        campos = linha.split("|")[1:-1]   # campos[0] = registro

        def f(i):
            return campos[i] if i < len(campos) else ""

        if f(0) == "0000" and header is None:
            start, end = _dia(f(3)), _dia(f(4))
            doc = _NAO_DIGITO_RE.sub("", f(6))
            if start is None or end is None or len(doc) != 14:
                raise ValueError(BAD_HEADER)
            header = {"cnpj": doc, "name": f(5), "uf": f(8), "start": start, "end": end}
        elif f(0) == "C100":
            key = _NAO_DIGITO_RE.sub("", f(8))
            if f(4) not in ("55", "65") or len(key) != 44:
                ignored += 1   # outro modelo (NF em papel etc.) ou chave inválida: fora do cruzamento
                continue
            entries.append({
                "line": numero, "operation": "entrada" if f(1) == "0" else "saida", "codSit": f(5), "series": f(6),
                "number": f(7), "key": key, "issuedAt": _dia(f(9)), "totalCents": centavos(f(11)),
                "icmsCents": centavos(f(21))})
    if header is None:
        raise ValueError(NO_HEADER)
    return {"header": header, "entries": entries, "ignored": ignored}


def _brl(cents) -> str:
    return "R$ " + fiscal_num.fmt_number(cents / 100, 2, 2)


def _divergencia(kind, key, number, document_id, sped, xml) -> dict:
    return {"kind": kind, "key": key, "number": number, "documentId": document_id, "sped": sped, "xml": xml}


def cross_check(entries: list, docs_por_chave: dict, docs_no_periodo: list) -> list:
    """Divergências entre o SPED e as notas (DocLite). `docs_por_chave` traz as notas achadas pelas chaves do arquivo,
    mesmo as de fora do período; `docs_no_periodo`, as emitidas dentro dele. Nota sem efeito não compara valores."""
    out = []
    no_sped = set()
    for e in entries:
        no_sped.add(e["key"])
        sem_efeito = e["codSit"] in SIT_SEM_EFEITO
        d = docs_por_chave.get(e["key"])
        if d is None:
            if not sem_efeito:   # cancelada ou inutilizada no SPED não precisa ter XML
                out.append(_divergencia("sem_xml", e["key"], e["number"], None, "%s (linha %d)" % (
                    _brl(e["totalCents"]), e["line"]), "XML não importado"))
            continue

        def achou(kind, sped, xml):
            out.append(_divergencia(kind, e["key"], e["number"] or d["number"], d["id"], sped, xml))

        if sem_efeito != d["cancelled"]:
            achou("situacao", "sem efeito (situação %s)" % e["codSit"] if sem_efeito else "regular",
                  "cancelada" if d["cancelled"] else "autorizada")
            continue
        if sem_efeito:
            continue
        if e["operation"] != d["direction"]:
            achou("operacao", e["operation"], d["direction"])
        if e["totalCents"] != d["totalCents"]:
            achou("valor", _brl(e["totalCents"]), _brl(d["totalCents"]))
        if e["icmsCents"] != d["icmsCents"]:
            achou("icms", _brl(e["icmsCents"]), _brl(d["icmsCents"]))
    for d in docs_no_periodo:
        if not d["cancelled"] and d["key"] not in no_sped:
            out.append(_divergencia("fora_do_sped", d["key"], d["number"], d["id"], "não escriturada neste arquivo",
                                    _brl(d["totalCents"])))
    return out


# ---------- gravação ----------

_COLUNAS = "SELECT id, key, number, total, vIcms, direction, cancelled FROM Document WHERE clientId = ? AND "


def _lite(d: dict) -> dict:
    return {"id": d["id"], "key": d["key"], "number": d["number"], "totalCents": d["total"], "icmsCents": d["vIcms"],
            "direction": d["direction"], "cancelled": bool(d["cancelled"])}


def _docs_para_cruzar(db, client_id: str, de: int, ate: int, keys: list) -> tuple:
    """(NF-e e NFC-e do período, {chave: nota} com elas e as achadas pelas chaves do arquivo)."""
    periodo = [_lite(d) for d in fiscal_db.rows(
        db, _COLUNAS + "model IN ('55', '65') AND issuedAt >= ? AND issuedAt <= ? ORDER BY rowid",
        (client_id, de, ate))]
    por_chave = {d["key"]: d for d in periodo}
    faltam = list(dict.fromkeys(k for k in keys if k not in por_chave))
    for i in range(0, len(faltam), 500):
        lote = faltam[i:i + 500]
        for d in fiscal_db.rows(db, _COLUNAS + "key IN (%s)" % ", ".join("?" * len(lote)), (client_id, *lote)):
            por_chave[d["key"]] = _lite(d)
    return periodo, por_chave


def _raizes(db, cliente: dict) -> set:
    """Raízes de CNPJ do cadastro e dos estabelecimentos (CPF não tem raiz)."""
    filiais = fiscal_db.rows(db, "SELECT cnpj FROM Establishment WHERE clientId = ?", (cliente["id"],))
    return {c[:8] for c in [cliente["cnpj"], *(f["cnpj"] for f in filiais)] if len(c) == 14}


def _cliente_do_arquivo(db, client_id, doc: str) -> dict:
    """O cliente do envio, ou o cadastrado com o CNPJ do arquivo; nunca um cliente de outro CNPJ."""
    if client_id:
        cliente = fiscal_db.one(db, "SELECT * FROM Client WHERE id = ?", (client_id,))
        if cliente is None:
            raise fiscal_db.not_found()
        if doc[:8] not in _raizes(db, cliente):
            raise ValueError("O SPED é do CNPJ %s, que não é do cliente %s. Escolha o cliente certo."
                             % (doc, cliente["name"]))
        return cliente
    for cliente in fiscal_db.rows(db, "SELECT * FROM Client ORDER BY rowid"):
        if doc[:8] in _raizes(db, cliente):
            return cliente
    raise ValueError("Nenhum cliente do escritório tem o CNPJ %s do SPED. Cadastre o cliente ou escolha-o no envio."
                     % doc)


def read_sped(data: bytes) -> dict:
    """Os bytes do arquivo lidos (SpedParsed). Não usa o banco: a fila lê fora da trava."""
    return parse_sped(decode_sped(data))


def process_sped(db, upload_id: str, file_name: str, data: bytes) -> str:
    """Lê o SPED, cruza com as notas e grava SpedFile, divergências e o resultado no envio. Devolve o id do SpedFile.
    Arquivo ruim ou de outro CNPJ: ValueError com a mensagem para o envio, sem gravar nada além de total = 0."""
    fiscal_db.update(db, "Upload", upload_id, {"total": 0})
    return import_sped(partial(nullcontext, db), upload_id, file_name, read_sped(data))


def import_sped(aberta, upload_id: str, file_name: str, lido: dict) -> str:
    """O mesmo para um SPED já lido. aberta() dá a conexão de cada passo (na fila, fiscal_jobs.session): um para
    consultar, outro para gravar, com o cruzamento (a parte lenta num arquivo grande) entre os dois, fora da trava.
    A gravação confere de novo o envio (a sessão) e o cliente."""
    header, entries = lido["header"], lido["entries"]
    with aberta() as db:
        envio = fiscal_db.one(db, "SELECT clientId FROM Upload WHERE id = ?", (upload_id,))
        if envio is None:
            raise fiscal_db.not_found()
        cliente = _cliente_do_arquivo(db, envio["clientId"], header["cnpj"])
        fim = header["end"] + fiscal_num.DIA_MS - 1   # até o fim do último dia
        periodo, por_chave = _docs_para_cruzar(db, cliente["id"], header["start"], fim, [e["key"] for e in entries])
    divergencias = cross_check(entries, por_chave, periodo)
    com_problema = len({d["key"] for d in divergencias})
    with aberta() as db, fiscal_db.tx(db):
        cliente = _cliente_do_arquivo(db, cliente["id"], header["cnpj"])   # ainda existe
        arquivo = fiscal_db.insert(db, "SpedFile", {
            "clientId": cliente["id"], "fileName": file_name, "cnpj": header["cnpj"], "periodStart": header["start"],
            "periodEnd": header["end"], "entries": len(entries), "ignored": lido["ignored"],
            "divergenceCount": len(divergencias)})
        for d in divergencias[:MAX_STORED_DIVERGENCES]:
            fiscal_db.insert(db, "SpedDivergence", {"spedFileId": arquivo, **d})
        fiscal_db.update(db, "Upload", upload_id, {
            "clientId": cliente["id"], "status": "CONCLUIDO", "total": len(entries), "processed": len(entries),
            "okCount": max(0, len(entries) - com_problema), "errorCount": com_problema,
            "message": "%d divergência(s) entre o SPED e as notas importadas." % len(divergencias) if divergencias
            else "O SPED confere com as notas importadas."})
    return arquivo


# ---------- rotas ----------

def _arquivo_dto(f: dict) -> dict:
    return {"id": f["id"], "fileName": f["fileName"], "cnpj": f["cnpj"],
            "periodStart": fiscal_num.iso(f["periodStart"]), "periodEnd": fiscal_num.iso(f["periodEnd"]),
            "entries": f["entries"], "ignored": f["ignored"], "divergenceCount": f["divergenceCount"],
            "createdAt": fiscal_num.iso(f["createdAt"])}


def list_sped(req) -> list:
    """Arquivos de SPED do cliente, do mais recente para o mais antigo."""
    client_id = req.q.get("clientId")
    if not isinstance(client_id, str) or not 1 <= len(client_id) <= 100:
        raise fiscal_db.invalid()
    cliente = fiscal_perm.own_client(req.db, client_id)
    return [_arquivo_dto(f) for f in fiscal_db.rows(
        req.db, "SELECT * FROM SpedFile WHERE clientId = ? ORDER BY createdAt DESC, id DESC LIMIT ?",
        (cliente["id"], MAX_LISTED))]


def get_sped(req) -> dict:
    """O arquivo, a contagem por tipo e uma página das divergências."""
    kind = fiscal_db.enum_query(req.q, "kind", KINDS)
    page = fiscal_db.int_query(req.q, "page", 0, 0, 100_000)
    size = fiscal_db.int_query(req.q, "size", 50, 1, 200)
    f = fiscal_db.one(req.db, "SELECT * FROM SpedFile WHERE id = ?", (req.params["id"],))
    if f is None:
        raise ApiError(404, NOT_FOUND)
    onde, args = "spedFileId = ?", [f["id"]]
    kinds = {r["kind"]: r["n"] for r in fiscal_db.rows(
        req.db, "SELECT kind, COUNT(*) AS n FROM SpedDivergence WHERE %s GROUP BY kind" % onde, args)}
    if kind:
        onde += " AND kind = ?"
        args.append(kind)
    total = req.db.execute("SELECT COUNT(*) FROM SpedDivergence WHERE " + onde, args).fetchone()[0]
    linhas = fiscal_db.rows(
        req.db, "SELECT id, kind, key, number, documentId, sped, xml FROM SpedDivergence WHERE %s"
        " ORDER BY kind, number, id LIMIT ? OFFSET ?" % onde, (*args, size, page * size))
    return {"file": _arquivo_dto(f), "kinds": kinds, "total": total,
            "truncated": f["divergenceCount"] > MAX_STORED_DIVERGENCES, "rows": linhas}
