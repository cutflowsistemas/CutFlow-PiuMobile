"""Usuários do acesso remoto (domínio hospedado e rede): login, senha e módulos liberados.

Arquivo: data/usuarios.json, escrito por store.atomic_write. A senha nunca fica em texto: scrypt com sal
próprio por usuário, conferida com hmac.compare_digest. Só o computador principal administra (server.py).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from pathlib import Path

import store

LOCK = threading.RLock()
LOGIN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,29}$")   # minúsculas, números, ponto, traço e sublinhado; 2 a 30
MODULO_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
PESSOA_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")   # id de pessoa nas Demandas
SENHA_MIN, SENHA_MAX = 8, 128
NOME_MAX = 60
MAX_USUARIOS = 200
CORE = ("produtos", "planejamento", "encaixe", "export", "presets")   # núcleo: telas do próprio Piu Core
LOCAIS = ("producao", "demandas", "custos", "indicadores", "fiscal")   # módulos de fábrica (local/<nome>/)
SCRYPT = (2 ** 14, 8, 1)   # n, r, p: ~16 MB e algumas dezenas de ms por conferência
_CACHE: dict = {}          # (mtime_ns, size) -> lista; relida quando o arquivo muda


class UsuarioErro(ValueError):
    """Pedido inválido: a mensagem vai para a tela."""


def _path() -> Path:
    return store.data_dir() / "usuarios.json"


def modulos_conhecidos(extra=()) -> frozenset:
    """Núcleo + módulos de fábrica + os que estão instalados agora (extra)."""
    return frozenset(CORE) | frozenset(LOCAIS) | frozenset(extra)


def hash_senha(senha: str) -> str:
    n, r, p = SCRYPT
    sal = secrets.token_bytes(16)
    dk = hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=n, r=r, p=p, dklen=32)
    return "scrypt$%d$%d$%d$%s$%s" % (n, r, p, sal.hex(), dk.hex())


_FALSO = hash_senha("sem-usuario")   # confere contra algo quando o login não existe: o tempo não diz se existe


def confere_senha(senha, guardado) -> bool:
    try:
        alg, n, r, p, sal, dk = str(guardado).split("$")
        if alg != "scrypt":
            return False
        n, r, p = int(n), int(r), int(p)
        if n > 2 ** 20 or r > 32 or p > 16:   # arquivo adulterado não vira pedido de memória gigante
            return False
        calc = hashlib.scrypt(str(senha).encode("utf-8"), salt=bytes.fromhex(sal), n=n, r=r, p=p, dklen=len(bytes.fromhex(dk)))
        return hmac.compare_digest(calc, bytes.fromhex(dk))
    except (ValueError, TypeError, MemoryError):
        return False


def _valido(u) -> bool:
    return (isinstance(u, dict) and isinstance(u.get("login"), str) and LOGIN_RE.match(u["login"])
            and isinstance(u.get("hash"), str) and isinstance(u.get("modulos"), list))


def _ler() -> list:
    p = _path()
    try:
        st = p.stat()
    except OSError:
        return []
    chave = (str(p), st.st_mtime_ns, st.st_size)
    hit = _CACHE.get("v")
    if hit and hit[0] == chave:
        return hit[1]
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []   # arquivo ruim = ninguém entra por usuário; a máquina principal segue entrando
    lista = [u for u in (raw.get("usuarios") if isinstance(raw, dict) else []) or [] if _valido(u)]
    _CACHE["v"] = (chave, lista)
    return lista


def _gravar(lista: list) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    store.atomic_write(p, json.dumps({"v": 1, "usuarios": lista}, ensure_ascii=False))
    _CACHE.pop("v", None)


def _limpa_login(login) -> str:
    login = login.strip().lower() if isinstance(login, str) else ""
    if not LOGIN_RE.match(login):
        raise UsuarioErro("Usuário inválido: use 2 a 30 letras minúsculas, números, ponto, traço ou sublinhado.")
    return login


def _limpa_senha(senha) -> str:
    if not isinstance(senha, str) or not (SENHA_MIN <= len(senha) <= SENHA_MAX):
        raise UsuarioErro("A senha precisa ter de %d a %d caracteres." % (SENHA_MIN, SENHA_MAX))
    return senha


def _limpa_modulos(mods, conhecidos) -> list:
    if not isinstance(mods, list) or not all(isinstance(m, str) and MODULO_RE.match(m) for m in mods):
        raise UsuarioErro("Módulos inválidos.")
    desconhecido = [m for m in mods if m not in conhecidos]
    if desconhecido:
        raise UsuarioErro("Módulo desconhecido: %s." % desconhecido[0])
    return [m for m in dict.fromkeys(mods)]   # sem repetidos, na ordem em que vieram


def _limpa_pessoa(valor, pessoas, lista, login) -> str | None:
    """Pessoa das Demandas a que o usuário fica ligado (None = sem ligação). pessoas = ids que existem lá, ou None se o
    módulo Demandas não está instalado. Cada pessoa só pode estar ligada a um usuário."""
    if valor is None or valor == "":
        return None
    if not isinstance(valor, str) or not PESSOA_RE.match(valor):
        raise UsuarioErro("Pessoa inválida.")
    if pessoas is None:
        raise UsuarioErro("O módulo Demandas não está instalado.")
    if valor not in pessoas:
        raise UsuarioErro("Pessoa não encontrada nas Demandas.")
    for u in lista:
        if u["login"] != login and u.get("pessoa") == valor:
            raise UsuarioErro("Essa pessoa já está ligada ao usuário @%s." % u["login"])
    return valor


def _limpa_nome(nome, login) -> str:
    if nome is None or (isinstance(nome, str) and not nome.strip()):
        return login
    if not isinstance(nome, str) or len(nome.strip()) > NOME_MAX or any(ord(c) < 32 for c in nome):
        raise UsuarioErro("Nome inválido (até %d caracteres)." % NOME_MAX)
    return nome.strip()


def publico(u: dict) -> dict:
    """O que a tela vê: nunca o hash."""
    return {"login": u["login"], "id": u["id"] if isinstance(u.get("id"), str) and u["id"] else None, "nome": u.get("nome") or u["login"], "modulos": list(u["modulos"]),
            "ativo": u.get("ativo", True) is True, "chao": u.get("chao") is True, "admin": u.get("admin") is True,
            "pessoa": u.get("pessoa") if isinstance(u.get("pessoa"), str) and u.get("pessoa") else None,
            "criado": u.get("criado"), "ultimo": u.get("ultimo")}


def listar() -> list:
    with LOCK:
        return [publico(u) for u in _ler()]


def obter(login) -> dict | None:
    """Registro completo (com hash) para o servidor decidir; None se não existe."""
    if not isinstance(login, str):
        return None
    with LOCK:
        for u in _ler():
            if u["login"] == login:
                return u
    return None


def criar(body: dict, conhecidos, pessoas=None) -> dict:
    with LOCK:
        lista = list(_ler())
        login = _limpa_login(body.get("login"))
        if any(u["login"] == login for u in lista):
            raise UsuarioErro("Já existe um usuário com esse nome de acesso.")
        if len(lista) >= MAX_USUARIOS:
            raise UsuarioErro("Limite de usuários atingido.")
        # "id": aleatório e nunca muda; um login excluído e criado de novo é outro cadastro (o Fiscal se liga a ele)
        u = {"login": login, "id": secrets.token_hex(16), "nome": _limpa_nome(body.get("nome"), login), "hash": hash_senha(_limpa_senha(body.get("senha"))),
             "modulos": _limpa_modulos(body.get("modulos", []), conhecidos), "ativo": body.get("ativo", True) is not False,
             "chao": body.get("chao") is True, "admin": body.get("admin") is True, "criado": time.strftime("%Y-%m-%d %H:%M"), "ultimo": None}
        u["pessoa"] = _limpa_pessoa(body.get("pessoa"), pessoas, lista, login)
        if u["pessoa"] and "demandas" not in u["modulos"]:
            u["modulos"].append("demandas")   # ligar a uma pessoa das Demandas libera as Demandas
        lista.append(u)
        _gravar(lista)
        return publico(u)


def editar(login, body: dict, conhecidos, pessoas=None) -> dict:
    """Muda só o que veio; senha vazia ou ausente mantém a atual. O login não muda (as sessões apontam para ele)."""
    with LOCK:
        lista = list(_ler())
        for i, u in enumerate(lista):
            if u["login"] != login:
                continue
            novo = dict(u)
            if "nome" in body:
                novo["nome"] = _limpa_nome(body.get("nome"), login)
            if body.get("senha") not in (None, ""):
                novo["hash"] = hash_senha(_limpa_senha(body.get("senha")))
            if "modulos" in body:
                novo["modulos"] = _limpa_modulos(body.get("modulos"), conhecidos)
            if "ativo" in body:
                novo["ativo"] = body.get("ativo") is True
            if "chao" in body:
                novo["chao"] = body.get("chao") is True
            if "admin" in body:
                novo["admin"] = body.get("admin") is True
            if "pessoa" in body and (body.get("pessoa") or None) != u.get("pessoa"):   # igual à de antes: nada a conferir (pode ter sido desativada)
                novo["pessoa"] = _limpa_pessoa(body.get("pessoa"), pessoas, lista, login)
            if novo.get("pessoa") and "demandas" not in novo["modulos"]:
                novo["modulos"] = novo["modulos"] + ["demandas"]
            lista[i] = novo
            _gravar(lista)
            return publico(novo)
    raise UsuarioErro("Usuário não encontrado.")


def excluir(login) -> bool:
    with LOCK:
        lista = list(_ler())
        resto = [u for u in lista if u["login"] != login]
        if len(resto) == len(lista):
            return False
        _gravar(resto)
        return True


def entrar(login, senha) -> dict | None:
    """Registro do usuário ativo se a senha confere; None em qualquer outro caso (mesmo tempo para todos)."""
    u = obter(login.strip().lower()) if isinstance(login, str) else None
    ok = confere_senha(senha if isinstance(senha, str) else "", u["hash"] if u else _FALSO)
    if not (u and ok and u.get("ativo", True) is True):
        return None
    with LOCK:   # marca o último acesso sem derrubar o login se a gravação falhar
        try:
            lista = list(_ler())
            for i, x in enumerate(lista):
                if x["login"] == u["login"]:
                    lista[i] = dict(x, ultimo=time.strftime("%Y-%m-%d %H:%M"))
                    _gravar(lista)
                    break
        except OSError:
            pass
    return u
