"""Segunda trava do tablet do chão (ctx["papel"] == "operador"): só vista, fila, chapa, entrar e apontar; vista enxuta."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import store

_spec = importlib.util.spec_from_file_location("producao_api_operador", HERE / "api.py")
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

PLAN = {"id": "pl1", "name": "Pedido 1", "op": "", "client": "ACME", "due": "2026-11-01", "status": "encaixado",
        "items": [{"id": "pr1", "qty": 3}], "cutList": [{"nn": "01", "key": "MDF · 15 mm"}], "cut": {}}
OPER = {"papel": "operador"}
NEGADO = ("Aparelho do chão de fábrica: só apontamento.")


class OperadorModulo(unittest.TestCase):
    def setUp(self):
        self._data = os.environ.get("NEST_DATA")
        self.dir = Path(tempfile.mkdtemp(prefix="prod-oper-"))
        os.environ["NEST_DATA"] = str(self.dir)
        store._write({**store.empty(), "plans": [json.loads(json.dumps(PLAN))], "products": [{"id": "pr1", "name": "Mesa"}]})
        api._FAILS.clear()
        api._clock = lambda: 1000.0
        doc = self.full("operador/salvar", {"row": {"nome": "João", "codigo": "1234"}})
        self.op = doc["operadores"][-1]["id"]
        self.full("operador/salvar", {"row": {"nome": "Inativo", "codigo": "9999", "ativo": False}})
        self.tarefas = self.full("op/gerar", {"plan": "pl1"})["tarefas"]

    def tearDown(self):
        if self._data is None:
            os.environ.pop("NEST_DATA", None)
        else:
            os.environ["NEST_DATA"] = self._data

    def full(self, rest, body):
        rev = api.handle("GET", "", {}, {})["rev"]
        return api.handle("POST", rest, {**body, "rev": rev}, {})

    def oper(self, method, rest, body=None):
        if method == "POST":
            body = {**(body or {}), "rev": api.handle("GET", "", {}, OPER)["rev"]}
        return api.handle(method, rest, body or {}, OPER)

    def negado(self, method, rest, body=None):
        with self.assertRaises(api.ApiError) as cm:
            self.oper(method, rest, body)
        self.assertEqual(cm.exception.status, 403, (method, rest))
        self.assertEqual(str(cm.exception), NEGADO)

    def test_vista_do_operador_sem_planos_nem_crono(self):
        self.assertIn("planos", api.handle("GET", "", {}, {}))   # o escritório segue com tudo
        doc = self.oper("GET", "")
        self.assertNotIn("planos", doc)
        self.assertEqual(doc["tempos"], [])
        self.assertEqual(doc["operadores"], [{"id": self.op, "nome": "João", "ativo": True}])   # só ativos, sem _rv
        for key in ("rev", "etapas", "ops", "tarefas", "eventos", "tempo", "produtos", "motivos"):
            self.assertIn(key, doc)
        self.assertNotIn("hash", json.dumps(doc))
        self.assertEqual(doc["ops"][0]["plano"], "Pedido 1")   # o chão vê o nome do planejamento só na OP

    def concluir(self, tid):
        for acao in ("iniciar", "concluir"):
            self.oper("POST", "apontar", {"tarefa": tid, "acao": acao, "operador": self.op, "codigo": "1234", "boas": 1})

    def test_chao_recebe_so_ops_abertas_e_as_tarefas_delas(self):
        st = store.load()
        st["plans"].append({**json.loads(json.dumps(PLAN)), "id": "pl2", "name": "Pedido 2",
                            "cutList": [{"nn": "01", "key": "MDF · 15 mm"}, {"nn": "02", "key": "MDF · 15 mm"}]})
        store._write(st)
        t2 = [t for t in self.full("op/gerar", {"plan": "pl2"})["tarefas"] if t["id"] != self.tarefas[0]["id"]]
        self.concluir(self.tarefas[0]["id"])   # OP do pl1 inteira concluída
        self.concluir(t2[0]["id"])             # OP do pl2 segue aberta, com uma concluída
        doc = self.oper("GET", "")
        aberta = next(o["id"] for o in api.handle("GET", "", {}, {})["ops"] if o["plan"] == "pl2")
        self.assertEqual([o["id"] for o in doc["ops"]], [aberta])
        self.assertEqual(sorted(t["id"] for t in doc["tarefas"]), sorted(t["id"] for t in t2))
        self.assertEqual(sorted(doc["tempo"]), sorted(t["id"] for t in t2))
        self.assertIn("concluida", {t["situacao"] for t in doc["tarefas"]})
        full = api.handle("GET", "", {}, {})   # o escritório segue com tudo
        self.assertEqual(len(full["ops"]), 2)
        self.assertEqual(len(full["tarefas"]), 3)
        self.assertEqual(len(full["tempo"]), 3)

    def test_rotas_do_chao_funcionam(self):
        tid = self.tarefas[0]["id"]
        self.assertEqual(self.oper("GET", "fila/corte")["tarefas"][0]["id"], tid)
        with self.assertRaises(api.ApiError) as cm:   # sem encaixe salvo: 404, não 403
            self.oper("GET", "chapa/" + tid)
        self.assertEqual(cm.exception.status, 404)
        self.assertEqual(self.oper("POST", "entrar", {"operador": self.op, "codigo": "1234"})["id"], self.op)
        doc = self.oper("POST", "apontar", {"tarefa": tid, "acao": "iniciar", "operador": self.op, "codigo": "1234"})
        self.assertEqual(doc["tarefas"][0]["situacao"], "andamento")
        self.assertNotIn("planos", doc)   # a resposta do apontamento também é a vista enxuta

    def test_resto_responde_403(self):
        for rest in ("op/gerar", "operador/salvar", "etapa/salvar", "etapa/apagar", "tempo/salvar", "crono/calcular",
                     "fila/corte", "chapa/x", "", "Entrar", "apontar/", "../apontar"):
            self.negado("POST", rest, {"plan": "pl1", "row": {"nome": "X", "codigo": "1111"}})
        for rest in ("entrar", "apontar", "op", "fila", "chapa", "x/fila/corte"):
            self.negado("GET", rest)
        self.negado("PUT", "apontar")
        doc = api.handle("GET", "", {}, {})
        self.assertEqual([o["nome"] for o in doc["operadores"]], ["João", "Inativo"])   # nada foi gravado
        self.assertEqual(len(doc["ops"]), 1)


if __name__ == "__main__":
    unittest.main()
