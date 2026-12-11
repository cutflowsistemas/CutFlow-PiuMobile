"""Avisos do escritório (controllers/notifications.ts e models/notification.ts). O aviso geral é lido por pessoa."""
from __future__ import annotations

import json

import fiscal_db
import fiscal_num

# avisos que citam notas ou clientes: basta uma das permissões para ver; tipo fora da lista vale para todos
QUEM_VE = {
    "DADOS_APAGADOS": ("notas", "gestao"),
    "NOTAS_ALTERADAS": ("notas", "importar", "gestao"),
    "CLIENT_DELETED": ("clientes", "gestao"),
}


def create_notification(db, type: str, title: str, message: str, severity: str = "INFO", user_id=None,
                        link=None) -> str:
    """Grava um aviso; sem user_id ele é de todos."""
    return fiscal_db.insert(db, "Notification", {"userId": user_id, "type": type, "title": title, "message": message,
                                                 "link": link, "severity": severity})


def _visiveis(me: dict) -> tuple:
    """(condição, valores) sobre Notification n: gerais ou da pessoa, sem os tipos que o perfil não alcança."""
    escondidos = [t for t, quem in QUEM_VE.items() if not any(p in me["permissions"] for p in quem)]
    sql = "(n.userId IS NULL OR n.userId = ?) AND n.type NOT IN (SELECT value FROM json_each(?))"
    return sql, [me["id"], json.dumps(escondidos)]


def list_notifications(req) -> list:
    onde, valores = _visiveis(req.me)
    linhas = fiscal_db.rows(req.db, (
        "SELECT n.id, n.userId, n.type, n.title, n.message, n.link, n.severity, n.createdAt, r.readAt AS lido"
        " FROM Notification n LEFT JOIN NotificationRead r ON r.notificationId = n.id AND r.userId = ?"
        " WHERE %s ORDER BY n.createdAt DESC, n.id DESC LIMIT 15") % onde, [req.me["id"], *valores])
    return [{"id": n["id"], "officeId": "cutflow", "userId": n["userId"], "type": n["type"], "title": n["title"],
             "message": n["message"], "link": n["link"], "severity": n["severity"],
             "createdAt": fiscal_num.iso(n["createdAt"]), "readAt": fiscal_num.iso(n["lido"])} for n in linhas]


def mark_read(req) -> dict:
    """Sem "ids", marca todos os visíveis. Id de aviso que a pessoa não vê é ignorado, sem erro nem pista."""
    b = {} if req.b is None else req.b
    if not isinstance(b, dict) or set(b) - {"ids"}:
        raise fiscal_db.invalid()
    onde, valores = _visiveis(req.me)
    if "ids" in b:
        ids = b["ids"]
        if not (isinstance(ids, list) and len(ids) <= 50 and all(isinstance(i, str) and len(i) <= 100 for i in ids)):
            raise fiscal_db.invalid()
        onde += " AND n.id IN (SELECT value FROM json_each(?))"
        valores.append(json.dumps(ids))
    eu = req.me["id"]
    with fiscal_db.tx(req.db):
        novos = fiscal_db.rows(req.db, (
            "SELECT n.id FROM Notification n WHERE %s AND NOT EXISTS (SELECT 1 FROM NotificationRead r"
            " WHERE r.notificationId = n.id AND r.userId = ?) ORDER BY n.rowid LIMIT 200") % onde, [*valores, eu])
        agora = fiscal_db.now_ms()
        for n in novos:
            fiscal_db.insert(req.db, "NotificationRead", {"notificationId": n["id"], "userId": eu, "readAt": agora})
    return {"marked": len(novos)}
