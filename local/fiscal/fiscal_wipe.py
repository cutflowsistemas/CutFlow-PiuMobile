"""Apagar dados (services/wipe.ts e controllers/admin.ts). Cada limpeza e o aviso dela valem juntos, ou nada vale.
Depois de apagar em massa o banco é compactado (fiscal_db.compact)."""
from __future__ import annotations

import json

import fiscal_avisos
import fiscal_db
import fiscal_perm
from fiscal_db import ApiError

CONFIRME = "Digite APAGAR para confirmar."
SEM_NOTA = "Nota não encontrada."
APAGADO = "Interrompido: as notas foram apagadas durante a importação. Envie de novo."
ROTULOS = {"57": "CT-e", "65": "NFC-e"}   # os outros modelos saem como "NF-e", como no original


def wipe_client_data(db, client_ids=None) -> dict:
    """Apaga notas (itens e achados), envios e rodadas de auditoria dos clientes; None = o banco todo. Nunca toca em
    perfis, vínculos, clientes, estabelecimentos, regras, histórico das notas ou SPED."""
    do_cliente, valores = "", ()
    if client_ids is not None:
        do_cliente = " WHERE clientId IN (SELECT value FROM json_each(?))"   # sem teto de variáveis do SQLite
        valores = (json.dumps(list(client_ids)),)
    da_nota = " WHERE documentId IN (SELECT id FROM Document%s)" % do_cliente
    passos = (("findings", "Finding", da_nota), ("items", "DocumentItem", da_nota), ("documents", "Document", do_cliente),
              ("uploads", "Upload", do_cliente), ("auditRuns", "AuditRun", do_cliente))
    with fiscal_db.tx(db):
        return {chave: db.execute("DELETE FROM %s%s" % (tabela, onde), valores).rowcount
                for chave, tabela, onde in passos}


def _avisar(req, total: int, de_onde: str) -> None:
    notas = "1 nota" if total == 1 else "%d notas" % total
    fiscal_avisos.create_notification(req.db, "DADOS_APAGADOS", "Notas apagadas",
                                      "%s apagou %s %s." % (req.me["name"], notas, de_onde), severity="WARN")


def delete_note(req) -> dict:
    """Apaga uma nota (itens e achados vão junto)."""
    with fiscal_db.tx(req.db):
        doc = fiscal_db.one(req.db, (
            "SELECT id, number, model,"
            " (SELECT COUNT(*) FROM DocumentItem WHERE documentId = d.id) AS items,"
            " (SELECT COUNT(*) FROM Finding WHERE documentId = d.id) AS findings"
            " FROM Document d WHERE id = ?"), (req.params["id"],))
        if doc is None:
            raise ApiError(404, SEM_NOTA)
        req.db.execute("DELETE FROM Document WHERE id = ?", (doc["id"],))
        _avisar(req, 1, "(%s %s)" % (ROTULOS.get(doc["model"], "NF-e"), doc["number"]))
    return {"documents": 1, "items": doc["items"], "findings": doc["findings"], "uploads": 0, "auditRuns": 0}


def wipe_client(req) -> dict:
    """Apaga todas as notas, envios e auditorias de um cliente."""
    with fiscal_db.tx(req.db):
        cliente = fiscal_perm.own_client(req.db, req.params["id"])
        feito = wipe_client_data(req.db, [cliente["id"]])
        _avisar(req, feito["documents"], "de %s" % cliente["name"])
    fiscal_db.compact(req.db)
    return feito


def wipe_all(req) -> dict:
    """Apaga as notas de todos os clientes. Exige {"confirm": "APAGAR"}. Envio sem cliente fica, como no original, mas
    o que ainda não terminou vira erro: a fila para nele e não traz as notas de volta."""
    if not isinstance(req.b, dict) or req.b.get("confirm") != "APAGAR":
        raise ApiError(400, CONFIRME)
    with fiscal_db.tx(req.db):
        feito = wipe_client_data(req.db, [c["id"] for c in fiscal_db.rows(req.db, "SELECT id FROM Client")])
        req.db.execute("UPDATE Upload SET status = 'ERRO', message = ? WHERE status IN ('PENDENTE', 'PROCESSANDO')",
                       (APAGADO,))
        _avisar(req, feito["documents"], "de todos os clientes do escritório")
    fiscal_db.compact(req.db)
    return feito


def summary(req) -> list:
    """Notas e envios por cliente, para a tela de Gestão."""
    return fiscal_db.rows(req.db, (
        "SELECT id, name, cnpj,"
        " (SELECT COUNT(*) FROM Document WHERE clientId = c.id) AS notes,"
        " (SELECT COUNT(*) FROM Upload WHERE clientId = c.id) AS uploads"
        " FROM Client c ORDER BY name, id"))
