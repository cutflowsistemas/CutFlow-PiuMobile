"""Quem está pedindo e o que pode: o login do Piu Core no lugar do login do original.

O usuarios.json do Piu Core é só lido. O vínculo (UserBinding) guarda o papel e o perfil de um cadastro (login e id
aleatório gravado na criação): um login apagado e criado de novo não herda o anterior.
"""
from __future__ import annotations

import hashlib

import usuarios

from fiscal_db import ApiError, one, rows, safe_json

SCREENS = ("inicio", "importar", "clientes", "notas", "auditoria", "nfse", "simulador", "creditos", "ia", "ajuda", "gestao")
ACTIONS = ("auditoria.rodar", "clientes.enriquecer", "notas.reprocessar", "dados.apagar", "clientes.gerenciar")
ALL_PERMISSIONS = SCREENS + ACTIONS

MACHINE_ID = "maquina"
MACHINE_NAME = "Computador principal"
OFFICE_ID = "cutflow"
OFFICE_NAME = "Piu Core"

FORBIDDEN = "Seu perfil não tem acesso a esta área."
ADMIN_ONLY = "Só administradores do escritório podem fazer isso."


def user_id(login: str, marca) -> str:
    """Identificador do usuário no Fiscal (me.id, userId das tabelas): estável para o mesmo login e marca."""
    return "u" + hashlib.sha256(("%s\0%s" % (login, marca or "")).encode("utf-8")).hexdigest()[:24]


def id_of(u: dict) -> str:
    """O id no Fiscal de um usuário do Piu Core (registro do cadastro ou item da lista). A marca é o id aleatório gravado
    na criação; cadastro antigo, sem ele, usa a data de criação. Trocar a senha ou o nome e entrar não mexem nelas."""
    marca = u.get("id")
    return user_id(u["login"], marca if isinstance(marca, str) and marca else u.get("criado"))


def _dto(uid: str, name: str, email: str, role: str, permissions) -> dict:
    return {"id": uid, "name": name, "email": email, "role": role, "officeId": OFFICE_ID, "officeName": OFFICE_NAME,
            "permissions": list(permissions), "mustChangePassword": False}


def load_me(db, ctx: dict) -> tuple:
    """(UserDTO, vinculado). Sem vínculo, só a rota "me" responde. Aparelho do chão de fábrica e papel desconhecido: 403.
    Computador principal e administrador do Piu Core têm tudo (papel OWNER: não são rebaixados)."""
    papel = ctx.get("papel")
    if papel == "maquina":
        return _dto(MACHINE_ID, MACHINE_NAME, "", "OWNER", ALL_PERMISSIONS), True
    if papel != "completo":
        raise ApiError(403, FORBIDDEN)
    login = ctx.get("usuario")
    u = usuarios.obter(login)
    if u is None or u.get("ativo", True) is not True:
        login = login if isinstance(login, str) else ""
        return _dto("", ctx.get("nome") or login, login, "ANALISTA", ()), False
    uid = id_of(u)
    name = u.get("nome") or login
    if ctx.get("admin") is True:
        return _dto(uid, name, login, "OWNER", ALL_PERMISSIONS), True
    v = one(db, "SELECT b.role, b.active, p.permissions FROM UserBinding b"
                " LEFT JOIN Profile p ON p.id = b.profileId WHERE b.id = ?", (uid,))
    if v and v["active"]:
        if v["role"] in ("ADMIN", "OWNER"):
            return _dto(uid, name, login, v["role"], ALL_PERMISSIONS), True
        if v["permissions"] is not None:   # tem perfil; permissões ilegíveis = nenhuma (falha fechada)
            lista = safe_json(v["permissions"], [])
            perms = [p for p in lista if isinstance(p, str)] if isinstance(lista, list) else []
            return _dto(uid, name, login, "ANALISTA", perms), True
    return _dto(uid, name, login, "ANALISTA", ()), False


def require(me: dict, perms, admin: bool = False) -> None:
    """Todas as permissões da rota; com admin, também não ser ANALISTA (quem só tem a tela Gestão só lê)."""
    if any(p not in me["permissions"] for p in perms):
        raise ApiError(403, FORBIDDEN)
    if admin and me["role"] == "ANALISTA":
        raise ApiError(403, ADMIN_ONLY)


def own_client(db, client_id) -> dict:
    """O cliente pedido (ownClient): 400 se não veio ou não é texto, 404 se não existe."""
    if client_id is not None and (not isinstance(client_id, str) or len(client_id) > 100):
        raise ApiError(400, "Cliente inválido.")
    if not client_id:
        raise ApiError(400, "Escolha um cliente.")
    c = one(db, "SELECT * FROM Client WHERE id = ?", (client_id,))
    if c is None:
        raise ApiError(404, "Cliente não encontrado.")
    return c


def cutflow_users(db) -> list:
    """Os usuários do Piu Core (sem senha), cada um com o id no Fiscal e o vínculo (ou None). Vínculo de login
    apagado ou recriado não aparece nem conta."""
    vinculos = {v["id"]: v for v in rows(db, "SELECT * FROM UserBinding")}
    out = []
    for u in usuarios.listar():
        uid = id_of(u)
        out.append({"id": uid, "login": u["login"], "nome": u["nome"], "admin": u["admin"], "chao": u["chao"],
                    "ativo": u["ativo"], "criado": u.get("criado"), "binding": vinculos.get(uid)})
    return out


def user_name(uid) -> str:
    """Nome de quem tem esse id ("" se não existe mais): autor de envios e substituições feitos em segundo plano."""
    if uid == MACHINE_ID:
        return MACHINE_NAME
    return next((u["nome"] for u in usuarios.listar() if id_of(u) == uid), "")
