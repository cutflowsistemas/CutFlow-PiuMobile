"""Clientes do escritório (controllers/clients.ts e a lista que está em controllers/dashboard.ts)."""
from __future__ import annotations

import re

import fiscal_avisos
import fiscal_cnpj
import fiscal_db
import fiscal_num
import fiscal_perm
import fiscal_wipe
from fiscal_db import ApiError

REGIMES = ("SIMPLES_NACIONAL", "MEI", "LUCRO_PRESUMIDO", "LUCRO_REAL", "A_DEFINIR")
RAIZ_REPETIDA = "Já existe o cliente %s com esta raiz de CNPJ. Matriz e filiais ficam no mesmo cliente."
_IBGE = re.compile(r"[0-9]{7}")
_UF = re.compile(r"[A-Z]{2}")


# ---------- validação do corpo (também usada pela Gestão) ----------

def tamanho(v):
    """Comprimento em caracteres (pontos de código), como o zod do original; None se não é texto (ou traz metade de um
    par substituto, que não entra no banco)."""
    if not isinstance(v, str):
        return None
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        return None
    return len(v)


def texto(v, maximo: int, minimo: int = 0) -> str:
    """z.string().trim().min(minimo).max(maximo): o texto aparado, ou 400."""
    s = v.strip(fiscal_num._JS_ESPACOS) if isinstance(v, str) else v
    n = tamanho(s)
    if n is None or not minimo <= n <= maximo:
        raise fiscal_db.invalid()
    return s


def _codigo(v, formato, ajuste=str):
    """Campo de formato fixo: ausente, nulo e "" passam; o resto, aparado e ajustado, tem de casar."""
    if v is None or v == "":
        return v
    s = ajuste(v.strip(fiscal_num._JS_ESPACOS)) if isinstance(v, str) else ""
    if not formato.fullmatch(s):
        raise fiscal_db.invalid()
    return s


def _entrada(b) -> dict:
    """O cadastro sem o CNPJ, textos aparados; o que não veio é None."""
    if not isinstance(b, dict) or b.get("regime") not in REGIMES:
        raise fiscal_db.invalid()
    d = {"name": texto(b.get("name"), 200, 2), "regime": b["regime"]}
    for campo, maximo in (("tradeName", 200), ("city", 100), ("cnae", 20)):
        v = b.get(campo)
        d[campo] = None if v is None else texto(v, maximo)
    d["cityCode"] = _codigo(b.get("cityCode"), _IBGE)
    d["uf"] = _codigo(b.get("uf"), _UF, str.upper)
    return d


def _colunas(d: dict) -> dict:
    return {campo: valor or None for campo, valor in d.items()}


# ---------- rotas ----------

def list_clients(req) -> list:
    """O seletor de cliente precisa da lista para todo mundo; documento, atividade e filiais só para quem tem a tela
    Clientes (ou gerencia clientes)."""
    contagem, filiais = {}, {}
    for r in fiscal_db.rows(req.db, "SELECT clientId, status, COUNT(*) AS n FROM Document GROUP BY clientId, status"):
        contagem.setdefault(r["clientId"], {})[r["status"]] = r["n"]
    for e in fiscal_db.rows(req.db, "SELECT id, clientId, label, cnpj FROM Establishment ORDER BY rowid"):
        filiais.setdefault(e["clientId"], []).append({"id": e["id"], "label": e["label"], "cnpj": e["cnpj"]})
    completo = any(p in req.me["permissions"] for p in ("clientes", "clientes.gerenciar"))
    out = []
    for c in fiscal_db.rows(req.db, "SELECT * FROM Client ORDER BY name, id"):
        notas = contagem.get(c["id"], {})
        total = sum(notas.values())
        valem = total - notas.get("cancelada", 0)
        certas = notas.get("ok", 0) + notas.get("atencao", 0)
        out.append({
            "id": c["id"], "name": c["name"], "tradeName": c["tradeName"], "cnpj": c["cnpj"] if completo else "",
            "regime": c["regime"], "city": c["city"], "uf": c["uf"],
            "cityCode": c["cityCode"] if completo else None, "cnae": c["cnae"] if completo else None,
            "totalNotes": total, "conformity": fiscal_num.js_round(certas / valem * 100) if valem else None,
            "establishments": filiais.get(c["id"], []) if completo else []})
    return out


def create_client(req) -> dict:
    d = _entrada(req.b)
    cru = req.b.get("cnpj")
    if not isinstance(cru, str) or not fiscal_cnpj.cnpj_valido(cru):
        raise fiscal_db.invalid()
    cnpj = fiscal_cnpj.only_digits(cru)
    ordem = cnpj[8:12]
    matriz = ordem == "0001"
    label = "Matriz" if matriz else "Filial %s" % (ordem if d["city"] is None else d["city"])
    with fiscal_db.tx(req.db):   # conferir e gravar juntos: dois cadastros ao mesmo tempo não repetem a raiz
        mesmo = fiscal_db.one(req.db, (
            "SELECT name FROM Client c WHERE substr(cnpj, 1, 8) = :raiz OR EXISTS (SELECT 1 FROM Establishment e"
            " WHERE e.clientId = c.id AND substr(e.cnpj, 1, 8) = :raiz) ORDER BY c.rowid LIMIT 1"), {"raiz": cnpj[:8]})
        if mesmo:
            raise ApiError(409, RAIZ_REPETIDA % mesmo["name"])
        cid = fiscal_db.insert(req.db, "Client", {"cnpj": cnpj, **_colunas(d)})
        fiscal_db.insert(req.db, "Establishment", {"clientId": cid, "cnpj": cnpj, "label": label, "isMatriz": matriz})
    return {"id": cid}


def update_client(req) -> dict:
    """O CNPJ não muda: as notas já importadas dependem dele."""
    cliente = fiscal_perm.own_client(req.db, req.params["id"])
    fiscal_db.update(req.db, "Client", cliente["id"], _colunas(_entrada(req.b)))
    return {"ok": True}


def delete_client(req) -> dict:
    with fiscal_db.tx(req.db):
        cliente = fiscal_perm.own_client(req.db, req.params["id"])
        b = {} if req.b is None else req.b
        if not isinstance(b, dict) or not isinstance(b.get("confirm", ""), str):
            raise fiscal_db.invalid()
        if b.get("confirm") != "APAGAR":
            raise ApiError(400, fiscal_wipe.CONFIRME)
        notas = req.db.execute("SELECT COUNT(*) FROM Document WHERE clientId = ?", (cliente["id"],)).fetchone()[0]
        req.db.execute("DELETE FROM Client WHERE id = ?", (cliente["id"],))   # o resto sai em cascata
        fiscal_avisos.create_notification(req.db, "CLIENT_DELETED", "Cliente excluído", "%s excluiu %s e %d nota(s)."
                                          % (req.me["name"], cliente["name"], notas))
    fiscal_db.compact(req.db)
    return {"notes": notas}
