"""Produção direto no api.py: código do operador, OP sem duplicar, corte no planejamento, cálculos e entradas ruins."""

import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import store
import producao_calc as calc

_spec = importlib.util.spec_from_file_location("producao_api_teste", HERE / "api.py")
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

PLAN = {"id": "pl1", "name": "Pedido <b>1</b>", "op": "", "client": "ACME", "due": "2026-11-01", "status": "encaixado",
        "items": [{"id": "pr1", "qty": 3}],
        "cutList": [{"nn": "01", "key": "MDF · 15 mm", "products": ["Mesa"]}, {"nn": "02", "key": "MDF · 15 mm", "products": ["Mesa"]}],
        "cut": {}}


class Base(unittest.TestCase):
    def setUp(self):
        self._data = os.environ.get("NEST_DATA")
        self.dir = Path(tempfile.mkdtemp(prefix="prod-api-"))
        os.environ["NEST_DATA"] = str(self.dir)
        store._write({**store.empty(), "plans": [json.loads(json.dumps(PLAN))], "products": [{"id": "pr1", "name": "Mesa"}]})
        api._FAILS.clear()
        api._clock = lambda: 1000.0

    def tearDown(self):
        if self._data is None:
            os.environ.pop("NEST_DATA", None)
        else:
            os.environ["NEST_DATA"] = self._data

    def get(self, rest=""):
        return api.handle("GET", rest, {}, {})

    def post(self, rest, body, rev=None):
        if rev is None:
            rev = self.get()["rev"]
        return api.handle("POST", rest, {**body, "rev": rev}, {})

    def status(self, rest, body, rev=None, method="POST"):
        with self.assertRaises(api.ApiError) as ctx:
            if method == "GET":
                self.get(rest)
            else:
                self.post(rest, body, rev)
        return ctx.exception.status

    def operador(self, nome="João", codigo="1234"):
        doc = self.post("operador/salvar", {"row": {"nome": nome, "codigo": codigo}})
        return doc["operadores"][-1]["id"]

    def gerar(self):
        return self.post("op/gerar", {"plan": "pl1"})

    def apontar(self, tarefa, acao, op, codigo="1234", **kw):
        return self.post("apontar", {"tarefa": tarefa, "acao": acao, "operador": op, "codigo": codigo, **kw})


class OperadorTests(Base):
    def test_hash_nunca_sai_e_codigo_guardado_com_sal(self):
        op = self.operador()
        doc = self.get()
        self.assertEqual(set(doc["operadores"][0]), {"id", "nome", "ativo", "_rv"})
        raw = json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))["operadores"][0]
        self.assertEqual(set(raw), {"id", "nome", "ativo", "sal", "hash", "_rv"})   # o código em si não é guardado
        self.assertNotEqual(raw["hash"], "1234")
        self.assertEqual(len(raw["sal"]), 32)
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["id"], op)

    def test_codigo_errado_e_bloqueio_depois_de_5(self):
        op = self.operador()
        for _ in range(4):
            self.assertEqual(self.status("entrar", {"operador": op, "codigo": "0000"}), 403)
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["id"], op)   # zera
        for _ in range(5):
            self.assertEqual(self.status("entrar", {"operador": op, "codigo": "9999"}), 403)
        self.assertEqual(self.status("entrar", {"operador": op, "codigo": "1234"}), 429)   # certo, mas bloqueado
        api._clock = lambda: 1061.0
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["id"], op)

    def test_bloqueio_vale_no_apontamento_e_e_por_operador(self):
        a, b = self.operador("A", "1111"), self.operador("B", "2222")
        t = self.gerar()["tarefas"][0]["id"]
        for _ in range(5):
            self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "iniciar", "operador": a, "codigo": "0000"}), 403)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "iniciar", "operador": a, "codigo": "1111"}), 429)
        self.assertEqual(self.apontar(t, "iniciar", b, "2222")["tarefas"][0]["situacao"], "andamento")

    def test_codigo_invalido_e_operador_inativo(self):
        for bad in ("123", "12345", "abcd", 1234, None):
            self.assertEqual(self.status("operador/salvar", {"row": {"nome": "X", "codigo": bad}}), 400, bad)
        op = self.operador()
        self.post("operador/salvar", {"row": {"id": op, "nome": "João", "ativo": False}})
        self.assertEqual(self.status("entrar", {"operador": op, "codigo": "1234"}), 404)
        self.assertEqual(self.status("entrar", {"operador": "nao-existe", "codigo": "1234"}), 404)
        self.assertEqual(self.status("entrar", {"operador": "../x", "codigo": "1234"}), 400)

    def test_bloqueio_acaba_no_segundo_exato_e_zera_a_conta(self):
        op = self.operador()
        for _ in range(5):
            self.assertEqual(self.status("entrar", {"operador": op, "codigo": "0000"}), 403)
        api._clock = lambda: 1059.9
        self.assertEqual(self.status("entrar", {"operador": op, "codigo": "1234"}), 429)
        api._clock = lambda: 1060.0   # bloqueado até 1000 + 60: no instante exato já entra
        for _ in range(4):   # depois do bloqueio a conta recomeça do zero: 4 erros ainda não bloqueiam
            self.assertEqual(self.status("entrar", {"operador": op, "codigo": "0000"}), 403)
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["id"], op)
        self.assertNotIn(op, api._FAILS)   # acerto sem nada em curso: a entrada some

    def test_hash_roda_sem_o_lock(self):
        op = self.operador()
        real, travado = api._hash, []

        def conta(codigo, sal):
            travado.append(api.LOCK.locked())
            return real(codigo, sal)
        api._hash = conta
        try:
            api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})
            self.assertEqual(self.status("entrar", {"operador": op, "codigo": "0000"}), 403)
        finally:
            api._hash = real
        self.assertEqual(travado, [False, False])
        self.assertEqual(api._FAILS[op], [1, 0.0, 0])

    def test_palpites_em_paralelo_nao_passam_de_5(self):
        op = self.operador()
        real, solta = api._hash, threading.Event()

        def lento(codigo, sal):   # os 5 primeiros ficam presos dentro do hash
            solta.wait(10)
            return real(codigo, sal)
        api._hash = lento
        out = []

        def palpite():
            try:
                api.handle("POST", "entrar", {"operador": op, "codigo": "0000"}, {})
                out.append(200)
            except api.ApiError as e:
                out.append(e.status)
        try:
            ths = [threading.Thread(target=palpite) for _ in range(5)]
            for t in ths:
                t.start()
            while api._FAILS.get(op, [0, 0, 0])[2] < 5:
                time.sleep(0.01)
            for _ in range(3):   # com 5 em curso, o 6º ao 8º nem calculam
                palpite()
            solta.set()
            for t in ths:
                t.join(10)
        finally:
            api._hash = real
        self.assertEqual(sorted(out), [403] * 5 + [429] * 3)
        self.assertEqual(self.status("entrar", {"operador": op, "codigo": "1234"}), 429)   # bloqueado

    def test_codigo_trocado_durante_o_hash_da_409(self):
        op = self.operador()
        real = api._hash

        def troca(codigo, sal):
            api._hash = real
            self.post("operador/salvar", {"row": {"id": op, "nome": "João", "codigo": "5678"}})
            return real(codigo, sal)
        api._hash = troca
        try:
            self.assertEqual(self.status("entrar", {"operador": op, "codigo": "1234"}), 409)
        finally:
            api._hash = real
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "5678"}, {})["id"], op)

    def test_erro_no_hash_nao_prende_a_contagem(self):
        op = self.operador()
        real = api._hash
        api._hash = lambda c, s: (_ for _ in ()).throw(RuntimeError("x"))
        try:
            with self.assertRaises(RuntimeError):
                api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})
        finally:
            api._hash = real
        self.assertEqual(api._FAILS[op], [1, 0.0, 0])   # conta como erro e libera o em_curso

    def test_editar_sem_codigo_mantem_o_antigo(self):
        op = self.operador()
        self.post("operador/salvar", {"row": {"id": op, "nome": "João Silva"}})
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["nome"], "João Silva")


class OpTests(Base):
    def test_gerar_duas_vezes_nao_duplica(self):
        doc = self.gerar()
        self.assertEqual(len(doc["ops"]), 1)
        self.assertEqual([t["chapa"] for t in doc["tarefas"]], ["01", "02"])
        self.assertEqual(doc["ops"][0]["numero"], "OP-0001")
        self.assertEqual((doc["ops"][0]["cliente"], doc["ops"][0]["prazo"]), ("ACME", "2026-11-01"))
        doc = self.gerar()
        self.assertEqual((len(doc["ops"]), len(doc["tarefas"])), (1, 2))
        # etapa nova por produto: gerar de novo só cria as que faltam
        self.post("etapa/salvar", {"row": {"nome": "Montagem", "ordem": 2, "por": "produto"}})
        doc = self.gerar()
        self.assertEqual(len(doc["tarefas"]), 3)
        mont = doc["tarefas"][-1]
        self.assertEqual((mont["produto"], mont["qtd"], mont["chapa"]), ("pr1", 3, None))
        self.assertEqual(len(self.gerar()["tarefas"]), 3)

    def test_plano_inexistente_ou_sem_encaixe(self):
        self.assertEqual(self.status("op/gerar", {"plan": "nada"}), 404)
        self.assertEqual(self.status("op/gerar", {"plan": "a/b"}), 400)
        store._write({**store.empty(), "plans": [{"id": "pl2", "name": "x"}]})
        self.assertEqual(self.status("op/gerar", {"plan": "pl2"}), 400)

    def test_concluir_corte_marca_cut_no_planejamento(self):
        op = self.operador()
        doc = self.gerar()
        t1, t2 = (t["id"] for t in doc["tarefas"])
        self.apontar(t1, "iniciar", op)
        self.apontar(t1, "pausar", op, motivo="setup")
        self.apontar(t1, "retomar", op)
        doc = self.apontar(t1, "concluir", op, boas=1, refugo=0)
        plan = store.load()["plans"][0]
        self.assertEqual(set(plan["cut"]), {"01"})
        self.assertEqual(plan["status"], "em_corte")
        self.assertEqual(doc["ops"][0]["situacao"], "em_andamento")
        self.apontar(t2, "iniciar", op)
        doc = self.apontar(t2, "concluir", op, boas=1, refugo=0)
        plan = store.load()["plans"][0]
        self.assertEqual((set(plan["cut"]), plan["status"]), ({"01", "02"}, "cortado"))
        self.assertEqual(doc["ops"][0]["situacao"], "concluida")
        self.assertEqual([e["acao"] for e in doc["eventos"]], ["iniciar", "pausar", "retomar", "concluir", "iniciar", "concluir"])
        hist = store.read_history()
        self.assertIn("plan.cut", json.dumps(hist))

    def test_entregue_continua_entregue(self):
        st = store.load()
        st["plans"][0]["status"] = "entregue"
        store._write(st)
        op = self.operador()
        t = self.gerar()["tarefas"][0]["id"]
        self.apontar(t, "iniciar", op)
        self.apontar(t, "concluir", op, boas=1)
        plan = store.load()["plans"][0]
        self.assertEqual((plan["status"], list(plan["cut"])), ("entregue", ["01"]))

    def test_transicoes_invalidas(self):
        op = self.operador()
        t = self.gerar()["tarefas"][0]["id"]
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "pausar", "operador": op, "codigo": "1234", "motivo": "setup"}), 409)
        self.apontar(t, "iniciar", op)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "pausar", "operador": op, "codigo": "1234", "motivo": "café"}), 400)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "explodir", "operador": op, "codigo": "1234"}), 400)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "concluir", "operador": op, "codigo": "1234", "boas": -1}), 400)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "concluir", "operador": op, "codigo": "1234", "boas": True}), 400)
        self.assertEqual(self.status("apontar", {"tarefa": "t-nada", "acao": "iniciar", "operador": op, "codigo": "1234"}), 404)


class ArquivoTests(Base):
    """Perto do teto, OP concluída vai para producao-arquivo.json: o apontamento nunca para por limite."""

    def setUp(self):
        super().setUp()
        self._max = api.MAX
        api.MAX = dict(api.MAX, eventos=4)   # 80% = 3,2 eventos

    def tearDown(self):
        api.MAX = self._max
        super().tearDown()

    def arq(self):
        return json.loads((self.dir / "producao-arquivo.json").read_text(encoding="utf-8"))

    def raw(self):
        return json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))

    def test_op_concluida_sai_com_tarefas_e_eventos(self):
        op = self.operador()
        tarefas = self.gerar()["tarefas"]
        for t in tarefas:
            self.apontar(t["id"], "iniciar", op)
            doc = self.apontar(t["id"], "concluir", op, boas=1)
        self.assertEqual((doc["ops"], doc["tarefas"], doc["arquivadas"]), ([], [], 1))
        arq = self.arq()
        self.assertEqual((len(arq["ops"]), len(arq["tarefas"]), len(arq["eventos"])), (1, 2, 4))
        self.assertEqual(arq["ops"][0]["situacao"], "concluida")
        raw = self.raw()
        self.assertEqual((raw["eventos"], raw["arquivo"]["planos"], raw["arquivo"]["numero"]), ([], ["pl1"], 1))
        self.assertEqual(api._next_numero(raw), "OP-0002")   # número arquivado não volta
        self.assertTrue(self.get()["planos"][0]["gerada"])
        self.assertEqual(self.status("op/gerar", {"plan": "pl1"}), 409)
        self.assertNotIn("arquivadas", api.handle("GET", "", {}, {"papel": "operador"}))

    def test_op_aberta_nunca_sai(self):
        api.MAX = dict(self._max, eventos=3)   # 80% = 2,4
        op = self.operador()
        t1, t2 = self.gerar()["tarefas"]
        self.apontar(t1["id"], "iniciar", op)
        self.apontar(t1["id"], "concluir", op, boas=1)
        doc = self.apontar(t2["id"], "iniciar", op)   # 3 eventos, OP ainda aberta
        self.assertEqual(len(doc["ops"]), 1)
        self.assertFalse((self.dir / "producao-arquivo.json").exists())
        self.assertEqual(self.status("apontar", {"tarefa": t2["id"], "acao": "concluir", "operador": op, "codigo": "1234",
                                                 "boas": 1}), 400)   # teto de verdade só com OP aberta

    def test_mais_antiga_primeiro_e_sem_duplicar(self):
        api.MAX = dict(self._max, ops=3, tarefas=100, eventos=100)   # 80% = 2,4 OPs; para em 60% = 1,8 (só a aberta fica)
        ev = lambda t, h: {"t": "2026-10-%02dT08:00:00" % h, "tarefa": t, "operador": "o", "acao": "concluir", "motivo": ""}
        doc = {"rev": 5, "etapas": [], "operadores": [], "tempos": [],
               "ops": [{"id": "nova", "plan": "p1", "numero": "OP-0009", "situacao": "concluida"},
                       {"id": "velha", "plan": "p2", "numero": "OP-0003", "situacao": "concluida"},
                       {"id": "aberta", "plan": "p3", "numero": "OP-0010", "situacao": "em_andamento"}],
               "tarefas": [{"id": "tn", "op": "nova"}, {"id": "tv", "op": "velha"}, {"id": "ta", "op": "aberta"}],
               "eventos": [ev("tn", 20), ev("tv", 2), ev("ta", 1)]}
        copia = json.loads(json.dumps(doc))
        api._arquivar(doc)
        self.assertEqual([o["id"] for o in doc["ops"]], ["aberta"])
        self.assertEqual([e["tarefa"] for e in doc["eventos"]], ["ta"])
        self.assertEqual((doc["arquivo"]["numero"], doc["arquivo"]["planos"], doc["arquivo"]["ops"]), (9, ["p1", "p2"], 2))
        api._arquivar(copia)   # gravação que caiu antes de enxugar o principal: arquiva de novo sem repetir
        arq = self.arq()
        # a de último apontamento mais antigo vai primeiro
        self.assertEqual(([o["id"] for o in arq["ops"]], [t["id"] for t in arq["tarefas"]], len(arq["eventos"])),
                         (["velha", "nova"], ["tn", "tv"], 2))

    def test_abaixo_do_limite_nada_muda(self):
        doc = {"ops": [{"id": "o", "situacao": "concluida"}], "tarefas": [], "eventos": []}
        api._arquivar(doc)
        self.assertNotIn("arquivo", doc)
        api.MAX = dict(self._max, ops=5)   # exatamente 80% (4 de 5) ainda não arquiva
        doc = {"ops": [{"id": str(i), "situacao": "concluida"} for i in range(4)], "tarefas": [], "eventos": []}
        api._arquivar(doc)
        self.assertNotIn("arquivo", doc)
        self.assertFalse((self.dir / "producao-arquivo.json").exists())

    def doc(self, *ops):
        """ops: (id, criada, n_tarefas, n_eventos, dia do evento, situacao)."""
        d = {"ops": [], "tarefas": [], "eventos": []}
        for oid, criada, nt, ne, dia, sit in ops:
            d["ops"].append({"id": oid, "plan": "p" + oid, "numero": "OP-%04d" % len(d["ops"]), "situacao": sit, "criada": criada})
            for i in range(nt):
                d["tarefas"].append({"id": "%s-t%d" % (oid, i), "op": oid})
            for i in range(ne):
                d["eventos"].append({"t": "2026-10-%02dT08:00:%02d" % (dia, i), "tarefa": "%s-t0" % oid, "acao": "concluir"})
        return d

    def test_para_assim_que_cai_a_60_por_cento(self):
        # pela contagem de tarefas: tirar só a B (3 tarefas, apontada em 10/10) já basta; A (sem apontamento,
        # criada depois) fica. Se a ordem ou a conta estivessem erradas, A sairia junto.
        api.MAX = dict(self._max, ops=100, tarefas=10, eventos=100)
        doc = self.doc(("A", "2026-10-25T08:00:00", 1, 0, 0, "concluida"), ("B", "2026-10-01T08:00:00", 3, 1, 10, "concluida"),
                       ("X", "2026-10-01T08:00:00", 5, 0, 0, "aberta"))
        api._arquivar(doc)
        self.assertEqual([o["id"] for o in doc["ops"]], ["A", "X"])
        self.assertEqual(len(doc["tarefas"]), 6)
        # pelos eventos: B tem 4 eventos; tirar B leva de 9 para 5 (≤ 6), A fica
        api.MAX = dict(self._max, ops=100, tarefas=100, eventos=10)
        doc = self.doc(("A", "2026-10-25T08:00:00", 1, 0, 0, "concluida"), ("B", "2026-10-01T08:00:00", 1, 4, 10, "concluida"),
                       ("X", "2026-10-01T08:00:00", 1, 5, 20, "aberta"))
        api._arquivar(doc)
        self.assertEqual([o["id"] for o in doc["ops"]], ["A", "X"])
        # pelas OPs: 9 de 10; tirar 3 leva a 6 (60%): a 4ª concluída fica
        api.MAX = dict(self._max, ops=10, tarefas=100, eventos=100)
        doc = self.doc(*[(str(i), "2026-10-%02dT08:00:00" % (i + 1), 0, 0, 0, "concluida" if i < 4 else "aberta") for i in range(9)])
        api._arquivar(doc)
        self.assertEqual([o["id"] for o in doc["ops"]], [str(i) for i in range(3, 9)])

    def test_soma_ao_que_ja_estava_arquivado(self):
        api.MAX = dict(self._max, ops=1, tarefas=100, eventos=100)
        antigo = {"ops": [{"id": "Z", "plan": "pZ"}], "tarefas": [{"id": "Z-t0", "op": "Z"}], "eventos": [{"tarefa": "Z-t0"}]}
        store.atomic_write(self.dir / "producao-arquivo.json", json.dumps(antigo))
        doc = self.doc(("B", "2026-10-01T08:00:00", 1, 1, 10, "concluida"))
        doc["arquivo"] = {"planos": ["pZ"], "numero": 50, "ops": 1}
        api._arquivar(doc)
        self.assertEqual(doc["arquivo"], {"planos": ["pB", "pZ"], "numero": 50, "ops": 2})
        arq = self.arq()
        self.assertEqual(([o["id"] for o in arq["ops"]], len(arq["tarefas"]), len(arq["eventos"])), (["Z", "B"], 2, 2))

    def test_numero_que_nao_e_OP_nao_conta(self):
        self.assertEqual(api._next_numero({"ops": [{"numero": "PED-77"}, {"numero": "OP-0003"}]}), "OP-0004")
        self.assertEqual(api._next_numero({"ops": [{"numero": "PED-77"}]}), "OP-0001")


class CacheTests(Base):
    def test_get_reaproveita_ate_o_arquivo_mudar(self):
        self.operador()
        a = api._load(cache=True)
        self.assertIs(api._load(cache=True), a)
        self.assertIsNot(api._load(), a)   # POST sempre relê: o doc é alterado
        self.operador("Maria", "5678")
        b = api._load(cache=True)
        self.assertIsNot(b, a)
        self.assertEqual(len(b["operadores"]), 2)


class ConflitoTests(Base):
    def test_rv_da_tarefa_mudada_da_409(self):
        a, b = self.operador("A", "1111"), self.operador("B", "2222")
        doc = self.gerar()
        t1, t2 = (t["id"] for t in doc["tarefas"])
        rev = doc["rev"]
        self.apontar(t1, "iniciar", a, "1111")
        # outra tarefa com a mesma rev velha passa; a mesma tarefa dá 409
        self.post("apontar", {"tarefa": t2, "acao": "iniciar", "operador": b, "codigo": "2222"}, rev)
        self.assertEqual(self.status("apontar", {"tarefa": t1, "acao": "pausar", "operador": b, "codigo": "2222", "motivo": "setup"}, rev), 409)
        self.assertEqual(self.status("apontar", {"tarefa": t1, "acao": "pausar", "operador": b, "codigo": "2222", "motivo": "setup"}, "x"), 409)

    def test_rv_de_cadastro(self):
        op = self.operador()
        rev = self.get()["rev"]
        self.post("operador/salvar", {"row": {"id": op, "nome": "Primeiro"}}, rev)
        self.assertEqual(self.status("operador/salvar", {"row": {"id": op, "nome": "Segundo", "_rv": 0}}, rev), 409)
        self.assertEqual(self.get()["operadores"][0]["nome"], "Primeiro")


class PlanosTests(Base):
    def test_planos_trazem_filtros_do_gerar_op(self):
        pl = self.get()["planos"][0]
        self.assertEqual({k: pl[k] for k in ("prazo", "status", "materiais", "produtos")},
                         {"prazo": "2026-11-01", "status": "encaixado", "materiais": ["MDF · 15 mm"], "produtos": ["Mesa"]})

    def test_nome_com_html_volta_texto_e_prazo_invalido_vazio(self):
        st = store.load()
        st["products"][0]["name"] = "<img src=x onerror=alert(1)>"
        st["plans"][0]["due"] = "01/11/2026"
        store._write(st)
        pl = self.get()["planos"][0]
        self.assertEqual(pl["produtos"], ["<img src=x onerror=alert(1)>"])
        self.assertEqual(pl["prazo"], "")

    def test_op_traz_nome_do_planejamento_sem_gravar(self):
        self.gerar()
        self.assertEqual(self.get()["ops"][0]["plano"], "Pedido <b>1</b>")   # texto cru; a tela usa textContent
        self.assertNotIn("plano", json.loads(api._path().read_text(encoding="utf-8"))["ops"][0])
        st = store.load()
        st["plans"][0]["name"] = "y" * 300
        store._write(st)
        self.assertEqual(self.get()["ops"][0]["plano"], "y" * 120)
        st["plans"] = [p for p in st["plans"] if p["id"] != "pl1"]   # planejamento apagado: a OP segue, sem nome
        store._write(st)
        self.assertEqual(self.get()["ops"][0]["plano"], "")

    def test_plano_sem_nome_e_lixo_no_cadastro(self):
        self.gerar()
        st = store.load()
        st["plans"][0]["name"] = None
        st["plans"].append("lixo")   # entrada que não é objeto: ignorada, sem quebrar a vista
        st["products"].append("lixo")
        store._write(st)
        self.assertEqual(self.get()["ops"][0]["plano"], "")


class EntradaTests(Base):
    def test_nomes_com_html_ficam_texto(self):
        nome = '<img src=x onerror=alert(1)>'
        self.operador(nome)
        doc = self.post("etapa/salvar", {"row": {"nome": "<script>x</script>", "ordem": 2, "por": "chapa"}})
        self.assertEqual(doc["operadores"][0]["nome"], nome)
        self.assertIn("<script>x</script>", [e["nome"] for e in doc["etapas"]])
        self.assertEqual(self.get()["planos"][0]["nome"], "Pedido <b>1</b>")
        js = (HERE / "producao.js").read_text(encoding="utf-8")
        # só duas atribuições de innerHTML, ambas com texto fixo (ícone e botão)
        self.assertEqual(js.count(".innerHTML"), 2)
        self.assertNotIn("insertAdjacentHTML", js)

    def test_entradas_invalidas(self):
        for row in ({"nome": "", "por": "chapa"}, {"nome": "x" * 41, "por": "chapa"}, {"nome": "A", "por": "lote"},
                    {"nome": "A", "por": "chapa", "ordem": "1"}, {"nome": "a\x00b", "por": "chapa"}, {"nome": 5, "por": "chapa"}):
            self.assertEqual(self.status("etapa/salvar", {"row": row}), 400, row)
        self.assertEqual(self.status("etapa/salvar", {"row": "x"}), 400)
        self.assertEqual(self.status("etapa/salvar", {"row": {"id": "nao-tem", "nome": "A", "por": "chapa"}}), 404)
        self.assertEqual(self.status("etapa/apagar", {"id": "nao-tem"}), 404)
        self.assertEqual(self.status("nada", {}), 404)
        self.assertEqual(self.status("fila/nao-tem", {}, method="GET"), 404)
        self.assertEqual(self.status("fila/../x", {}, method="GET"), 400)
        with self.assertRaises(api.ApiError):
            api.handle("PUT", "", {}, {})

    def test_limite_de_etapas(self):
        for i in range(api.MAX["etapas"] - 1):
            self.post("etapa/salvar", {"row": {"nome": "E%d" % i, "ordem": 2, "por": "produto"}})
        self.assertEqual(self.status("etapa/salvar", {"row": {"nome": "demais", "ordem": 2, "por": "produto"}}), 400)

    def test_etapa_com_tarefas_nao_apaga(self):
        self.gerar()
        self.assertEqual(self.status("etapa/apagar", {"id": "corte"}), 400)

    def test_crono_invalido(self):
        for body in ({"ciclos_s": [1], "ritmo": 1, "tol": 0}, {"ciclos_s": [1, "2"], "ritmo": 1, "tol": 0},
                     {"ciclos_s": [1, 2], "ritmo": 0, "tol": 0}, {"ciclos_s": [1, 2], "ritmo": 1, "tol": -1},
                     {"ciclos_s": [1] * 501, "ritmo": 1, "tol": 0}, {"ciclos_s": [1, float("nan")], "ritmo": 1, "tol": 0}):
            self.assertEqual(self.status("crono/calcular", body), 400)
        ok = {"ciclos_s": [10, 12], "ritmo": 1, "tol": 0}
        self.assertEqual(self.status("tempo/salvar", {**ok, "produto": "nao-tem", "etapa": "corte"}), 404)
        self.assertEqual(self.status("tempo/salvar", {**ok, "produto": "pr1", "etapa": "nao-tem"}), 404)

    def test_telas_sem_dados(self):
        doc = self.get()
        self.assertEqual((doc["ops"], doc["tarefas"], doc["operadores"], doc["tempos"]), ([], [], [], []))
        self.assertEqual(doc["etapas"][0]["id"], "corte")
        self.assertEqual(self.get("fila/corte")["tarefas"], [])
        self.assertFalse((self.dir / "producao.json").exists())   # ler não grava


class CalcTests(Base):
    def test_tempo_real_com_pausas(self):
        ev = [{"t": "2026-10-24T08:00:00", "tarefa": "t1", "acao": "iniciar"},
              {"t": "2026-10-24T08:10:00", "tarefa": "t1", "acao": "pausar", "motivo": "setup"},
              {"t": "2026-10-24T08:12:00", "tarefa": "t2", "acao": "iniciar"},
              {"t": "2026-10-24T08:30:00", "tarefa": "t1", "acao": "retomar"},
              {"t": "2026-10-24T08:35:30", "tarefa": "t1", "acao": "pausar", "motivo": "intervalo"},
              {"t": "2026-10-24T09:00:00", "tarefa": "t1", "acao": "retomar"},
              {"t": "2026-10-24T09:04:00", "tarefa": "t1", "acao": "concluir"}]
        # 10 min + 5 min 30 s + 4 min = 19 min 30 s
        self.assertEqual(calc.tempo_real(ev, "t1"), 1170)
        self.assertEqual(calc.tempo_real(ev, "t2"), 0)
        self.assertEqual(calc.tempo_real(ev, "t2", "2026-10-24T08:13:00"), 60)

    def test_cronoanalise_a_mao(self):
        # x̄=11, s=√2,5=1,5811; n=(1,96·1,5811/(0,05·11))²=31,75 → 32; TN=11·1,1=12,1; TP=12,1·1,15=13,915
        r = calc.crono([10, 12, 11, 13, 9], 1.1, 0.15)
        self.assertAlmostEqual(r["media"], 11)
        self.assertAlmostEqual(r["desvio"], 2.5 ** 0.5)
        self.assertEqual(r["n"], 32)
        self.assertAlmostEqual(r["tn"], 12.1)
        self.assertAlmostEqual(r["tp"], 13.915)
        self.assertAlmostEqual(calc.eficiencia(13.915, 3, 50), 0.8349)
        self.assertIsNone(calc.eficiencia(13.915, 3, 0))

    def test_eficiencia_sem_cronoanalise_pelo_apontamento_anterior(self):
        ev = lambda t, tid, acao: {"t": "2026-10-20T" + t, "tarefa": tid, "operador": "o", "acao": acao, "motivo": ""}
        tarefa = lambda tid, qtd: {"id": tid, "op": "op1", "etapa": "m", "chapa": None, "produto": "pr1", "qtd": qtd, "situacao": "concluida"}
        ap = lambda tp, em: {"produto": "pr1", "etapa": "m", "tp_s": tp, "origem": "apontamento", "em": "2026-10-20T" + em}
        doc = {"rev": 1, "etapas": [{"id": "m", "nome": "Montagem", "ordem": 1, "por": "produto"}], "operadores": [],
               "ops": [{"id": "op1", "plan": "pl1", "numero": "OP-1", "situacao": "concluida"}],
               "tarefas": [tarefa("a", 2), tarefa("b", 1)],
               "eventos": [ev("08:00:00", "a", "iniciar"), ev("08:10:00", "a", "concluir"),
                           ev("09:00:00", "b", "iniciar"), ev("09:10:00", "b", "concluir")],
               "tempos": [ap(300, "08:10:00"), ap(600, "09:10:00")]}
        tempo = api._view(doc)["tempo"]
        self.assertIsNone(tempo["a"]["ef"])        # só havia o apontamento dela mesma
        self.assertEqual(tempo["b"]["ef"], 0.5)    # TP 300 s da tarefa anterior × 1 ÷ 600 s
        doc["tempos"].append(ap(150, "09:05:00"))   # gravado durante b (outra tarefa): antes da conclusão, vale
        self.assertEqual(api._view(doc)["tempo"]["b"]["ef"], 0.25)

    def test_salvar_tempo_substitui_e_vira_eficiencia(self):
        self.post("etapa/salvar", {"row": {"nome": "Montagem", "ordem": 2, "por": "produto"}})
        etapa = self.get()["etapas"][-1]["id"]
        self.post("tempo/salvar", {"produto": "pr1", "etapa": etapa, "ciclos_s": [10, 12], "ritmo": 1, "tol": 0})
        doc = self.post("tempo/salvar", {"produto": "pr1", "etapa": etapa, "ciclos_s": [10, 12, 11, 13, 9], "ritmo": 1.1, "tol": 0.15})
        cr = [x for x in doc["tempos"] if x["origem"] == "cronoanalise"]
        self.assertEqual(len(cr), 1)
        r = calc.crono([10, 12, 11, 13, 9], 1.1, 0.15)
        self.assertEqual((cr[0]["tn_s"], cr[0]["tp_s"]), (round(r["tn"], 2), round(r["tp"], 2)))
        self.assertEqual(api.handle("POST", "crono/calcular", {"ciclos_s": [10, 12, 11, 13, 9], "ritmo": 1.1, "tol": 0.15}, {})["n"], 32)
        # tarefa por produto concluída: eficiência = TP × qtd ÷ tempo real, e o tempo entra como amostra
        op = self.operador()
        t = next(x for x in self.gerar()["tarefas"] if x["etapa"] == etapa)
        raw = json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))
        raw["eventos"] = [{"t": "2020-01-01T08:00:00", "tarefa": t["id"], "operador": op, "acao": "iniciar", "motivo": ""}]
        next(x for x in raw["tarefas"] if x["id"] == t["id"])["situacao"] = "andamento"
        store.atomic_write(self.dir / "producao.json", json.dumps(raw))
        doc = self.apontar(t["id"], "concluir", op, boas=3)
        real = calc.tempo_real(json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))["eventos"], t["id"])
        self.assertAlmostEqual(doc["tempo"][t["id"]]["ef"], round(cr[0]["tp_s"] * 3 / real, 3))
        amostra = [x for x in doc["tempos"] if x["origem"] == "apontamento"]
        self.assertEqual((amostra[0]["produto"], amostra[0]["etapa"]), ("pr1", etapa))


if __name__ == "__main__":
    unittest.main()
