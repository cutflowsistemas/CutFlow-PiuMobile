"""Relatório de auditoria em CSV e XLSX (services/audit-export.ts e a exportação de controllers/audit.ts).

O XLSX é escrito à mão (zipfile + OOXML) com a mesma estrutura que o exceljs do original gerava: planilhas "Resumo" e
"Achados", textos na tabela compartilhada (nunca fórmula) e números só no item e na contagem.
"""
from __future__ import annotations

import base64
import io
import re
import zipfile

import fiscal_acoes
import fiscal_db
import fiscal_num
import fiscal_perm
import fiscal_rules

EXPORT_HEADER = ["Nota", "Série", "Emissão", "Emitente", "CNPJ emitente", "Item", "CFOP", "Regra", "Severidade",
                 "Está no XML", "Deveria ser", "Como corrigir", "Base legal", "Chave", "Direção", "O que fazer"]
EXPORT_MAX_ROWS = 50_000
CSV_MIME = "text/csv; charset=utf-8"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_FORMULA_RE = re.compile(r"[=+\-@\t\r]")
_NUMERO_RE = re.compile(r"-?[0-9]+([.,][0-9]+)*")


# ---------- dados ----------

def _por_id(db, tabela: str, colunas: str, ids) -> dict:
    ids = list(ids)
    out = {}
    for i in range(0, len(ids), 500):
        lote = ids[i:i + 500]
        for r in fiscal_db.rows(db, "SELECT %s FROM %s WHERE id IN (%s)" % (
                colunas, tabela, ", ".join("?" * len(lote))), lote):
            out[r["id"]] = r
    return out


def list_for_export(db, condicoes: list, valores: list, max=EXPORT_MAX_ROWS) -> tuple:
    """(achados, cortado): até `max` achados, das notas mais recentes para as antigas, cada um com "document" (sem o
    xml, que é pesado) e "item" (ou None), dinheiro em reais. `condicoes` usam f (Finding) e d (Document) e vêm do
    código, nunca de quem pede. Lê um achado a mais só para saber se o teto cortou."""
    achados = fiscal_db.rows(
        db, "SELECT f.* FROM Finding f JOIN Document d ON d.id = f.documentId WHERE %s"
        " ORDER BY d.issuedAt DESC, f.rowid LIMIT ?" % (" AND ".join(condicoes) or "1"), (*valores, max + 1))
    cortado = len(achados) > max
    del achados[max:]
    colunas = ", ".join(c["name"] for c in fiscal_db.rows(db, "PRAGMA table_info(Document)") if c["name"] != "xml")
    notas = _por_id(db, "Document", colunas, {a["documentId"] for a in achados})
    itens = _por_id(db, "DocumentItem", "*", {a["itemId"] for a in achados if a["itemId"]})
    notas = {i: fiscal_num.from_db(n, fiscal_num.DOC_MONEY) for i, n in notas.items()}
    itens = {i: fiscal_num.from_db(n, fiscal_num.ITEM_MONEY) for i, n in itens.items()}
    for a in achados:
        a["document"] = notas[a["documentId"]]
        a["item"] = itens.get(a["itemId"])
    return achados, cortado


def export_rows(achados: list, regras: dict) -> list:
    """Uma linha por achado, na ordem de EXPORT_HEADER."""
    linhas = []
    for a in achados:
        nota, item = a["document"], a["item"]
        p = fiscal_acoes.present_finding(a, regras.get(a["ruleCode"]), item, nota)
        linhas.append([
            nota["number"], nota["series"], fiscal_num.date_br(nota["issuedAt"]), nota["emitterName"],
            nota["emitterCnpj"], item["n"] if item else "", item["cfop"] if item else "", p["title"], p["severity"],
            p["observed"], p["expected"], p["how"] or "", p["legalBasis"] or "", nota["key"],
            "Saída" if nota["direction"] == "saida" else "Entrada",
            fiscal_db.action_label(nota["direction"], p["action"], p["severity"])])
    return linhas


# ---------- CSV ----------

def neutralize_formula(s: str) -> str:
    """Texto do XML que o Excel abriria como fórmula ganha um apóstrofo; número negativo continua número."""
    if _FORMULA_RE.match(s) and not _NUMERO_RE.fullmatch(s):
        return "'" + s
    return s


def _celula_csv(v) -> str:
    return '"%s"' % neutralize_formula("" if v is None else str(v)).replace('"', '""')


def to_csv(rows: list) -> str:
    """Com BOM (o Excel abre os acentos certos), ponto e vírgula e CRLF."""
    return "﻿" + "\r\n".join(";".join(map(_celula_csv, r)) for r in [EXPORT_HEADER, *rows])


# ---------- XLSX ----------

MAX_CELULA = 32767   # caracteres (UTF-16) por célula: acima disso o Excel pede reparo
_PROIBIDOS_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff￾￿]")
_ESCAPES = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_TIPO = "application/vnd.openxmlformats-officedocument.spreadsheetml."
_ABAS = ("Resumo", "Achados")
# índices de cellXfs em _ESTILOS
_TITULO, _ALERTA, _NEGRITO = 1, 2, 3
_ESTILOS = (
    '<styleSheet xmlns="%s">'
    '<fonts count="4"><font><sz val="11"/><name val="Calibri"/><family val="2"/></font>'
    '<font><b/><sz val="14"/></font><font><b/><color rgb="FFC0392B"/></font><font><b/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>') % _NS


def _texto_xml(s: str) -> str:
    s = _PROIBIDOS_RE.sub("", s)
    if len(s) > MAX_CELULA // 2:
        s = s.encode("utf-16-le")[:MAX_CELULA * 2].decode("utf-16-le", "ignore")
    espaco = ' xml:space="preserve"' if s != s.strip() or "\n" in s else ""
    return "<si><t%s>%s</t></si>" % (espaco, s.translate(_ESCAPES))


def _folha(linhas: list, larguras: list, textos: dict, usos: list) -> str:
    """`linhas`: (valores, estilo) por linha; None não gera célula. Textos vão para a tabela `textos`."""
    xml = []
    for n, (valores, estilo) in enumerate(linhas, 1):
        s = ' s="%d"' % estilo if estilo else ""
        celulas = []
        for c, v in enumerate(valores):
            if v is None:
                continue
            ref = "%s%d" % (chr(ord("A") + c), n)
            if isinstance(v, int):
                celulas.append('<c r="%s"%s><v>%d</v></c>' % (ref, s, v))
            else:
                usos[0] += 1
                celulas.append('<c r="%s"%s t="s"><v>%d</v></c>' % (ref, s, textos.setdefault(str(v), len(textos))))
        if celulas:
            xml.append('<row r="%d"%s>%s</row>' % (n, s + ' customFormat="1"' if estilo else "", "".join(celulas)))
    cols = "".join('<col min="%d" max="%d" width="%d" customWidth="1"/>' % c for c in larguras)
    return '<worksheet xmlns="%s"><cols>%s</cols><sheetData>%s</sheetData></worksheet>' % (_NS, cols, "".join(xml))


def _relacoes(alvos: list) -> str:
    return '<Relationships xmlns="%s">%s</Relationships>' % (_NS_PKG, "".join(
        '<Relationship Id="rId%d" Type="%s/%s" Target="%s"/>' % (i, _NS_REL, tipo, alvo)
        for i, (tipo, alvo) in enumerate(alvos, 1)))


def to_xlsx(cliente: dict, rows: list, truncated_at=None) -> bytes:
    """Planilha do relatório. `truncated_at`: o relatório foi cortado nesse número de linhas."""
    resumo = [(["Piu Core Fiscal — Relatório de auditoria"], _TITULO), ([cliente["name"], cliente["cnpj"]], 0)]
    if truncated_at:
        resumo.append((["ATENÇÃO: relatório incompleto. Só as %s linhas mais recentes foram exportadas; filtre por "
                        "período ou direção para ver o restante." % fiscal_num.fmt_number(truncated_at)], _ALERTA))
    resumo += [([], 0), (["Regra", "Achados"], _NEGRITO)]
    por_regra = {}
    for r in rows:
        por_regra[str(r[7])] = por_regra.get(str(r[7]), 0) + 1
    resumo += [([titulo, n], 0) for titulo, n in sorted(por_regra.items(), key=lambda p: -p[1])]

    textos, usos = {}, [0]
    folhas = [
        _folha(resumo, [(1, 1, 50), (2, 2, 14)], textos, usos),
        _folha([(EXPORT_HEADER, _NEGRITO), *((r, 0) for r in rows)], [(1, len(EXPORT_HEADER), 18)], textos, usos)]
    numeros = range(1, len(folhas) + 1)
    partes = {
        "[Content_Types].xml": (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>%s</Types>') % "".join(
                '<Override PartName="/xl/%s.xml" ContentType="%s%s+xml"/>' % (nome, _TIPO, tipo)
                for nome, tipo in (("workbook", "sheet.main"), ("styles", "styles"),
                                   ("sharedStrings", "sharedStrings"),
                                   *(("worksheets/sheet%d" % n, "worksheet") for n in numeros))),
        "_rels/.rels": _relacoes([("officeDocument", "xl/workbook.xml")]),
        "xl/workbook.xml": '<workbook xmlns="%s" xmlns:r="%s"><sheets>%s</sheets></workbook>' % (
            _NS, _NS_REL, "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (aba, n, n)
                                  for n, aba in zip(numeros, _ABAS))),
        "xl/_rels/workbook.xml.rels": _relacoes(
            [*(("worksheet", "worksheets/sheet%d.xml" % n) for n in numeros), ("styles", "styles.xml"),
             ("sharedStrings", "sharedStrings.xml")]),
        "xl/styles.xml": _ESTILOS,
        "xl/sharedStrings.xml": '<sst xmlns="%s" count="%d" uniqueCount="%d">%s</sst>' % (
            _NS, usos[0], len(textos), "".join(map(_texto_xml, textos))),
        **{"xl/worksheets/sheet%d.xml" % n: xml for n, xml in zip(numeros, folhas)},
    }
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, xml in partes.items():
            z.writestr(nome, (_XML + xml).encode("utf-8"))
    return saida.getvalue()


# ---------- rota ----------

def export_report(req) -> dict:
    """GET audit/export: o arquivo em base64 e, se o teto cortou o relatório, em quantas linhas."""
    q = fiscal_db.scope_query(req.q)
    formato = fiscal_db.enum_query(req.q, "format", ("xlsx", "csv"), "xlsx")
    cliente = fiscal_perm.own_client(req.db, q.get("clientId"))
    sql, args = fiscal_db.scope_sql(q, "d.")
    maximo = EXPORT_MAX_ROWS
    achados, cortado = list_for_export(
        req.db, ["f.severity != 'ok'", "d.clientId = ?", *sql], [cliente["id"], *args], maximo)
    linhas = export_rows(achados, fiscal_rules.rule_map(req.db))
    if formato == "csv":
        dados, mime = to_csv(linhas).encode("utf-8"), CSV_MIME
    else:
        dados, mime = to_xlsx(cliente, linhas, maximo if cortado else None), XLSX_MIME
    nome = "auditoria-%s.%s" % (re.sub(r"[^0-9]", "", cliente["cnpj"]), formato)
    return {"file": {"name": nome, "mime": mime, "b64": base64.b64encode(dados).decode("ascii")},
            "truncatedAt": maximo if cortado else None}
