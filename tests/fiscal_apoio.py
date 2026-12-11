"""Apoio dos testes do módulo Fiscal (local/fiscal): dados num diretório temporário, usuários do Piu Core, contexto do
servidor, chamada pela api.py e fábricas mínimas de cliente e nota.

Uso (em local/fiscal/test_fiscal_*.py):

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
    from fiscal_apoio import FiscalTest, api, fiscal_db
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FISCAL = ROOT / "local" / "fiscal"
for _p in (str(FISCAL), str(ROOT / "tests"), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-fis-"))

import server
import usuarios

import fiscal_db
import fiscal_perm

# o mesmo objeto que o servidor carrega (server._LOCAL_MODS), para o teste direto e o teste por HTTP verem um só
api = server._load_local("fiscal", FISCAL / "api.py")

SENHA = "senha-de-teste-1"
AGORA = 1_792_501_200_000   # 2026-10-20T10:00:00-03:00


def cnpj(base12: str) -> str:
    """CNPJ válido (14 dígitos) a partir dos 12 primeiros."""
    for pesos in ((5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2), (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)):
        r = sum(int(d) * w for d, w in zip(base12, pesos)) % 11
        base12 += str(0 if r < 2 else 11 - r)
    return base12


class FiscalTest(unittest.TestCase):
    """Cada teste com NEST_DATA, banco, usuários e limites de requisição próprios."""

    def setUp(self):
        senha_barata = mock.patch.object(usuarios, "SCRYPT", (2, 1, 1))   # o hash da senha não está em teste aqui
        senha_barata.start()
        self.addCleanup(senha_barata.stop)
        anterior = os.environ.get("NEST_DATA")
        self.data = Path(tempfile.mkdtemp(prefix="nest-fis-data-"))
        os.environ["NEST_DATA"] = str(self.data)
        usuarios._CACHE.clear()
        api.reset_rate_limits()
        self._db = None

        def limpar():
            if self._db is not None:
                self._db.close()
            if anterior is None:
                os.environ.pop("NEST_DATA", None)
            else:
                os.environ["NEST_DATA"] = anterior
            usuarios._CACHE.clear()
            fiscal_db.forget()
            shutil.rmtree(self.data, ignore_errors=True)

        self.addCleanup(limpar)

    @property
    def db(self):
        if self._db is None:
            self._db = fiscal_db.open_db()
        return self._db

    # ---------- quem chama ----------

    @staticmethod
    def ctx_maquina() -> dict:
        return {"tab": None, "lease_owner": None, "pessoa": None, "papel": "maquina", "usuario": None, "nome": None,
                "admin": False}   # como o server.py: no computador principal quem vale é o papel

    def usuario(self, login: str, admin=False, chao=False, ativo=True, nome=None) -> dict:
        """Cria o usuário no cadastro do Piu Core (data/usuarios.json) e devolve o registro."""
        usuarios.criar({"login": login, "senha": SENHA, "nome": nome, "modulos": [], "admin": admin, "chao": chao,
                        "ativo": ativo}, usuarios.modulos_conhecidos())
        return usuarios.obter(login)

    def ctx_de(self, login: str) -> dict:
        """O ctx que o server.py monta para a sessão desse usuário (já criado)."""
        u = usuarios.obter(login)
        adm = bool(u and u.get("admin"))
        return {"tab": None, "lease_owner": None, "pessoa": None, "usuario": login,
                "nome": (u.get("nome") or login) if u else None, "admin": adm,
                "papel": "operador" if u and u.get("chao") and not adm else "completo"}

    def vincular(self, login: str, role="ANALISTA", permissions=None, active=True) -> str:
        """Vínculo do usuário no Fiscal; permissions (lista) cria um perfil para ele. Devolve o id do usuário."""
        u = usuarios.obter(login)
        uid = fiscal_perm.id_of(u)
        pid = None
        if permissions is not None:
            pid = fiscal_db.insert(self.db, "Profile", {"name": "Perfil " + login,
                                                         "permissions": json.dumps(permissions)})
        self.db.execute("DELETE FROM UserBinding WHERE id=?", (uid,))
        fiscal_db.insert(self.db, "UserBinding", {"id": uid, "login": login, "criado": u.get("criado") or "",
                                                  "role": role, "active": active, "profileId": pid})
        return uid

    def analista(self, permissions, login="ana") -> dict:
        self.usuario(login)
        self.vincular(login, permissions=list(permissions))
        return self.ctx_de(login)

    # ---------- chamadas ----------

    def chamar(self, method: str, path: str, q=None, b=None, ctx=None):
        """Chamada como a tela faz; devolve o conteúdo de "data"."""
        body = {"m": method, "q": q or {}, "b": b}
        return api.handle("POST", path, body, self.ctx_maquina() if ctx is None else ctx)["data"]

    def erro(self, status: int, method: str, path: str, q=None, b=None, ctx=None) -> str:
        """A chamada tem de falhar com esse status; devolve a mensagem."""
        with self.assertRaises(fiscal_db.ApiError) as pego:
            self.chamar(method, path, q, b, ctx)
        self.assertEqual(pego.exception.status, status, "%s %s: %s" % (method, path, pego.exception))
        return str(pego.exception)

    # ---------- dados ----------

    def novo_cliente(self, **cols) -> str:
        base = {"name": "Empresa Exemplo", "cnpj": cnpj("112223330001")}
        return fiscal_db.insert(self.db, "Client", {**base, **cols})

    def nova_nota(self, client_id: str, items=(), findings=(), **cols) -> str:
        """Nota gravada direto no banco (dinheiro em centavos). findings aceitam "itemN" para ligar ao item."""
        key = cols.get("key") or fiscal_db.new_id()
        base = {"clientId": client_id, "model": "55", "key": key, "number": "1", "series": "1", "direction": "entrada",
                "issuedAt": AGORA, "emitterCnpj": cnpj("223334440001"), "emitterName": "Fornecedor Exemplo",
                "xml": "<NFe/>"}
        doc_id = fiscal_db.insert(self.db, "Document", {**base, **cols})
        por_n = {}
        for i, item in enumerate(items, 1):
            row = {"documentId": doc_id, "n": i, **item}
            por_n[row["n"]] = fiscal_db.insert(self.db, "DocumentItem", row)
        for f in findings:
            row = {"documentId": doc_id, "ruleCode": "chave-dv", "field": "chave_acesso", "kind": "tecnica",
                   "severity": "erro", "observed": "1", "expected": "2", **f}
            n = row.pop("itemN", None)
            if n is not None:
                row["itemId"] = por_n[n]
            fiscal_db.insert(self.db, "Finding", row)
        return doc_id
