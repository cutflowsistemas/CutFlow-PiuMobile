"""Gestão: usuários e perfis de acesso (controllers/team.ts).

Os usuários são os do Piu Core (nome, login e senha só se mudam lá; o usuarios.json é só lido). Aqui se grava o vínculo
(UserBinding): papel, perfil e situação no Fiscal. Ler exige a tela Gestão; alterar, não ser analista (api.py).
"""
from __future__ import annotations

import fiscal_db
import fiscal_num
import fiscal_perm
from fiscal_clientes import tamanho, texto
from fiscal_db import ApiError

NO_CUTFLOW = "Nome, usuário e senha são alterados no módulo Usuários do Piu Core."
SEM_USUARIO = "Usuário não encontrado."
SO_O_DONO = "Só o dono do escritório altera a própria conta."
PROPRIA = "Você não pode desativar nem mudar o papel da própria conta."
DONO_FIXO = "A conta do dono do escritório não pode ser desativada nem mudar de papel."
ESCOLHA_PERFIL = "Escolha o perfil do analista."
SEM_PERFIL = "Perfil não encontrado."
NOME_REPETIDO = "Já existe um perfil com este nome."
EM_USO = "Há %d usuário(s) com este perfil. Troque o perfil deles antes de apagar."


# ---------- usuários ----------

def _pessoas(db) -> list:
    """Os usuários do Piu Core que usam o Fiscal: todos menos os aparelhos do chão (que não são administradores)."""
    return [u for u in fiscal_perm.cutflow_users(db) if u["admin"] or not u["chao"]]


def _usuario(db, u: dict) -> dict:
    """AdminUserDTO. Administrador do Piu Core é OWNER e não depende de vínculo."""
    vinculo = None if u["admin"] else u["binding"]
    v = vinculo or {"role": "OWNER" if u["admin"] else "ANALISTA", "active": 1, "profileId": None}
    perfil = fiscal_db.one(db, "SELECT name FROM Profile WHERE id = ?", (v["profileId"],))
    return {"id": u["id"], "name": u["nome"], "email": u["login"], "role": v["role"],
            "active": u["ativo"] and bool(v["active"]), "profile": perfil["name"] if perfil else None,
            "profileId": v["profileId"], "mustChangePassword": False,
            "createdAt": fiscal_num.iso(fiscal_num.parse_date(u["criado"]))}


def _achar(db, uid: str) -> dict:
    u = next((u for u in _pessoas(db) if u["id"] == uid), None)
    if u is None:
        raise ApiError(404, SEM_USUARIO)
    return u


def list_users(req) -> list:
    return [_usuario(req.db, u) for u in sorted(_pessoas(req.db), key=lambda u: u["nome"])]


def create_user(_req):
    raise ApiError(400, NO_CUTFLOW)


def _perfil_do_papel(db, papel: str, perfil_id):
    """Administrador não tem perfil; analista precisa de um que exista."""
    if papel == "ADMIN":
        return None
    if not perfil_id:
        raise ApiError(400, ESCOLHA_PERFIL)
    if fiscal_db.one(db, "SELECT id FROM Profile WHERE id = ?", (perfil_id,)) is None:
        raise ApiError(400, SEM_PERFIL)
    return perfil_id


def _mudancas(b) -> dict:
    if not isinstance(b, dict) or set(b) - {"name", "role", "profileId", "active", "password"}:
        raise fiscal_db.invalid()
    if "name" in b or "password" in b:
        raise ApiError(400, NO_CUTFLOW)
    perfil = b.get("profileId")
    if (("role" in b and b["role"] not in ("ADMIN", "ANALISTA"))
            or ("active" in b and not isinstance(b["active"], bool))
            or (perfil is not None and (tamanho(perfil) is None or tamanho(perfil) > 100))):
        raise fiscal_db.invalid()
    return b


def update_user(req) -> dict:
    b = _mudancas(req.b)
    papel, ativo = b.get("role"), b.get("active")   # None = não veio
    db = req.db
    with fiscal_db.tx(db):
        u = _achar(db, req.params["id"])
        alvo = _usuario(db, u)
        dono = alvo["role"] == "OWNER"
        if dono and req.me["role"] != "OWNER":
            raise ApiError(403, SO_O_DONO)
        if alvo["id"] == req.me["id"] and (ativo not in (None, alvo["active"]) or papel not in (None, alvo["role"])):
            raise ApiError(400, PROPRIA)
        if dono and (papel is not None or ativo is False):
            raise ApiError(400, DONO_FIXO)
        if u["admin"]:
            return alvo   # administrador do Piu Core: nada se grava (deixando de ser, não herda acesso daqui)
        novo = papel or alvo["role"]
        dados = {}
        if ativo is not None:
            dados["active"] = ativo
        if novo != alvo["role"]:
            dados["role"] = novo
        if novo != "OWNER" and ("role" in b or "profileId" in b):
            dados["profileId"] = _perfil_do_papel(db, novo, b["profileId"] if "profileId" in b else alvo["profileId"])
        if dados:
            if u["binding"] is None:
                fiscal_db.insert(db, "UserBinding", {"id": u["id"], "login": u["login"], "criado": u["criado"] or "",
                                                     "role": novo, **dados})
            else:
                fiscal_db.update(db, "UserBinding", u["id"], dados)
        return _usuario(db, _achar(db, u["id"]))


# ---------- perfis ----------

def _em_uso(db) -> dict:
    """{perfil: quantos usuários que existem e não são administradores do Piu Core estão ligados a ele}."""
    conta = {}
    for u in fiscal_perm.cutflow_users(db):
        if u["binding"] and not u["admin"]:
            pid = u["binding"]["profileId"]
            conta[pid] = conta.get(pid, 0) + 1
    return conta


def _perfil(p: dict, conta: dict) -> dict:
    lista = fiscal_db.safe_json(p["permissions"], [])
    permissoes = [x for x in lista if isinstance(x, str)] if isinstance(lista, list) else []
    return {"id": p["id"], "name": p["name"], "permissions": permissoes, "users": conta.get(p["id"], 0)}


def _achar_perfil(db, pid: str) -> dict:
    p = fiscal_db.one(db, "SELECT * FROM Profile WHERE id = ?", (pid,))
    if p is None:
        raise ApiError(404, SEM_PERFIL)
    return p


def _corpo_do_perfil(b) -> tuple:
    if not isinstance(b, dict) or set(b) != {"name", "permissions"}:
        raise fiscal_db.invalid()
    nome, lista = texto(b["name"], 60, 1), b["permissions"]
    if not (isinstance(lista, list) and len(lista) <= 60
            and all(tamanho(k) is not None and tamanho(k) <= 60 for k in lista)):
        raise fiscal_db.invalid()
    return nome, lista


def _colunas_do_perfil(db, nome: str, lista: list, exceto=None) -> dict:
    """Nome livre (sem olhar maiúsculas) e só permissões que existem, sem repetidas."""
    if any(p["id"] != exceto and p["name"].lower() == nome.lower()
           for p in fiscal_db.rows(db, "SELECT id, name FROM Profile")):
        raise ApiError(409, NOME_REPETIDO)
    for chave in lista:
        if chave not in fiscal_perm.ALL_PERMISSIONS:   # não vira permissão silenciosa
            raise ApiError(400, "Permissão desconhecida: %s." % chave)
    return {"name": nome, "permissions": fiscal_num.json_dumps(list(dict.fromkeys(lista)))}


def list_profiles(req) -> list:
    conta = _em_uso(req.db)
    return [_perfil(p, conta) for p in fiscal_db.rows(req.db, "SELECT * FROM Profile ORDER BY name, id")]


def create_profile(req) -> dict:
    nome, lista = _corpo_do_perfil(req.b)
    with fiscal_db.tx(req.db):
        pid = fiscal_db.insert(req.db, "Profile", _colunas_do_perfil(req.db, nome, lista))
        return _perfil(_achar_perfil(req.db, pid), {})


def update_profile(req) -> dict:
    nome, lista = _corpo_do_perfil(req.b)
    with fiscal_db.tx(req.db):
        pid = _achar_perfil(req.db, req.params["id"])["id"]
        fiscal_db.update(req.db, "Profile", pid, _colunas_do_perfil(req.db, nome, lista, exceto=pid))
        return _perfil(_achar_perfil(req.db, pid), _em_uso(req.db))


def delete_profile(req) -> dict:
    with fiscal_db.tx(req.db):
        pid = _achar_perfil(req.db, req.params["id"])["id"]
        usuarios_ligados = _em_uso(req.db).get(pid, 0)
        if usuarios_ligados:
            raise ApiError(409, EM_USO % usuarios_ligados)
        req.db.execute("DELETE FROM Profile WHERE id = ?", (pid,))
    return {"ok": True}
