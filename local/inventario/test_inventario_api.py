"""Rotas do Inventário chamadas direto no handle(): gravação, conflito, permissões, histórico, anexos e arquivo
danificado. Dados numa pasta temporária (NEST_DATA)."""

import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import importlib.util  # noqa: E402

import inventario_anexos as anexos  # noqa: E402

_spec = importlib.util.spec_from_file_location("inventario_api_teste", HERE / "api.py")
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

MAQUINA = {"papel": "maquina", "admin": False, "usuario": None, "nome": None}
ADMIN = {"papel": "completo", "admin": True, "usuario": "chefe", "nome": "Chefe"}
COMUM = {"papel": "completo", "admin": False, "usuario": "ana", "nome": "Ana"}
JPG = b"\xff\xd8\xff" + b"j" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 20
PDF = b"%PDF-1.4 teste"


def b64(dados):
    return base64.b64encode(dados).decode("ascii")


class Base(unittest.TestCase):
    def setUp(self):
        self._data = os.environ.get("NEST_DATA")
        self.tmp = tempfile.TemporaryDirectory(prefix="nest-inv-", ignore_cleanup_errors=True)
        self.data = Path(self.tmp.name)
        os.environ["NEST_DATA"] = str(self.data)

    def tearDown(self):
        if self._data is None:
            os.environ.pop("NEST_DATA", None)
        else:
            os.environ["NEST_DATA"] = self._data
        self.tmp.cleanup()

    def get(self, ctx=MAQUINA):
        return api.handle("GET", "", {}, ctx)

    def post(self, rota, corpo, ctx=MAQUINA):
        return api.handle("POST", rota, corpo, ctx)

    def falha(self, status, rota, corpo, ctx=MAQUINA, method="POST", trecho=None):
        with self.assertRaises(Exception) as e:
            api.handle(method, rota, corpo, ctx)
        self.assertEqual(getattr(e.exception, "status", None), status, str(e.exception))
        if trecho:
            self.assertIn(trecho, str(e.exception))

    def local(self, nome="Corte"):
        return next(x["id"] for x in self.get()["locais"] if x["nome"] == nome)

    def novo(self, ctx=MAQUINA, **mais):
        row = {"nome": "Serra", "cat": "Máquina", "local": self.local(), "cond": "novo", "valor": 100, **mais}
        out = self.post("salvar", {"item": row}, ctx)
        return out, next(i for i in out["itens"] if i["id"] == out["id"])

    def item(self, iid):
        return next(i for i in self.get()["itens"] if i["id"] == iid)

    def arquivo(self):
        return self.data / "inventario.json"


class VistaTests(Base):
    def test_vazio_traz_os_locais_padrao_sem_gravar(self):
        v = self.get()
        self.assertEqual((v["rev"], v["itens"], v["proximo"]), (0, [], "PM-0001"))
        self.assertEqual([x["nome"] for x in v["locais"]],
                         ["Corte", "Usinagem", "Montagem", "Pintura", "Expedição", "Almoxarifado", "Escritório"])
        self.assertEqual(len({x["id"] for x in v["locais"]}), 7)
        self.assertEqual(v["categorias"][0], "Máquina")
        self.assertFalse(self.arquivo().exists())

    def test_rede_para_o_link_da_etiqueta(self):
        self.addCleanup(api._NUCLEO.clear)
        api._NUCLEO.clear()
        self.assertEqual(self.get()["rede"], {"on": False, "porta": 0, "enderecos": [], "dominio": ""})   # sem o núcleo
        api.iniciar({"rede": lambda: {"on": True, "porta": 8080, "enderecos": ["192.168.0.10", "10.0.0.4"], "dominio": True}})
        self.assertEqual(self.get()["rede"], {"on": True, "porta": 8080, "enderecos": ["192.168.0.10", "10.0.0.4"], "dominio": ""})
        self.assertEqual(self.get(COMUM)["rede"]["porta"], 8080)
        api.iniciar({"rede": lambda: {"on": 0, "porta": "9000", "enderecos": []}})
        self.assertEqual(self.get()["rede"], {"on": False, "porta": 9000, "enderecos": [], "dominio": ""})

    def test_dominio_proprio_e_o_primeiro_de_nest_hosts(self):
        self.addCleanup(api._NUCLEO.clear)
        api._NUCLEO.clear()
        for env, esperado in (("core.cutflowgm.com.br,demandas.cutflowgm.com.br", "https://core.cutflowgm.com.br"),
                              (" Demandas.Exemplo.com.br ; outro.com ", "https://demandas.exemplo.com.br"),
                              ("-ruim, x_y ,ok.com", "https://ok.com"), ("", ""), ("   ", ""), ("@@,,;;", "")):
            with mock.patch.dict(os.environ, {"NEST_HOSTS": env}):
                self.assertEqual(self.get()["rede"]["dominio"], esperado, env)
        with mock.patch.dict(os.environ):
            os.environ.pop("NEST_HOSTS", None)
            self.assertEqual(self.get()["rede"]["dominio"], "")

    def test_rede_com_defeito_nao_derruba_a_vista(self):
        self.addCleanup(api._NUCLEO.clear)
        for ruim in (lambda: 1 / 0, lambda: {"on": True}, lambda: {"on": True, "porta": "x", "enderecos": []}):
            api.iniciar({"rede": ruim})
            self.assertEqual(self.get()["rede"], {"on": False, "porta": 0, "enderecos": [], "dominio": ""})
        api.iniciar(None)   # recarregar o módulo limpa o que havia
        self.assertEqual(api._NUCLEO, {})

    def test_quem_pode_apagar(self):
        self.assertTrue(self.get(MAQUINA)["pode_apagar"])
        self.assertTrue(self.get(ADMIN)["pode_apagar"])
        self.assertFalse(self.get(COMUM)["pode_apagar"])
        self.assertFalse(self.get({"papel": "completo", "admin": "sim"})["pode_apagar"])

    def test_rotas_desconhecidas(self):
        for method, rota in (("GET", "salvar"), ("GET", "x"), ("POST", ""), ("POST", "x"), ("PUT", "")):
            self.falha(404, rota, {}, method=method)


class SalvarTests(Base):
    def test_cria_com_codigo_historico_e_revisao(self):
        with mock.patch("time.time", return_value=1_700_000_000):
            out, it = self.novo(COMUM)
        self.assertEqual((out["rev"], it["cod"], it["_rv"], it["valor"], it["sit"]), (1, "PM-0001", 1, 100, "uso"))
        self.assertEqual((it["fotos"], it["docs"]), ([], []))
        self.assertEqual(it["hist"], [{"t": 1_700_000_000, "texto": "Cadastrado", "detalhe": "", "por": "Ana"}])
        self.assertEqual(out["proximo"], "PM-0002")
        self.assertEqual(json.loads(self.arquivo().read_text(encoding="utf-8"))["itens"][0]["id"], it["id"])

    def test_computador_principal_assina_o_historico(self):
        self.assertEqual(self.novo()[1]["hist"][0]["por"], "Computador principal")

    def test_codigo_informado_e_repetido(self):
        self.novo(cod="pat-77")
        self.assertEqual(self.get()["itens"][0]["cod"], "PAT-77")
        with self.assertRaises(Exception) as e:
            self.novo(cod="PAT-77")
        self.assertEqual(e.exception.status, 409)
        self.assertEqual(len(self.get()["itens"]), 1)

    def test_editar_mantem_codigo_e_nao_marca_o_proprio_como_repetido(self):
        out, it = self.novo()
        row = dict(it, nome="Serra nova")
        out = self.post("salvar", {"rev": 1, "item": row})
        novo = self.item(it["id"])
        self.assertEqual((out["rev"], novo["nome"], novo["cod"], novo["_rv"]), (2, "Serra nova", "PM-0001", 2))
        self.assertEqual(len(novo["hist"]), 1)   # nada de local ou situação mudou

    def test_editar_nao_aceita_historico_nem_anexos_do_cliente(self):
        _, it = self.novo()
        self.post("salvar", {"rev": 1, "item": dict(it, hist=[], fotos=[{"id": "a"}], docs=[{"id": "b"}], _rv=99)})
        novo = self.item(it["id"])
        self.assertEqual((len(novo["hist"]), novo["fotos"], novo["docs"], novo["_rv"]), (1, [], [], 2))

    def test_editar_local_e_situacao_entra_no_historico(self):
        _, it = self.novo()
        self.post("salvar", {"rev": 1, "item": dict(it, local=self.local("Pintura"), sit="parado")}, COMUM)
        textos = [h["texto"] for h in self.item(it["id"])["hist"]]
        self.assertEqual(textos, ["Cadastrado", "Movido de Corte para Pintura", "Status: Parado"])

    def test_conflito_so_quando_o_item_mudou_depois(self):
        _, a = self.novo()
        _, b = self.novo(nome="B")
        # a tela viu a rev 1: o item A não mudou desde então, o B sim
        self.post("salvar", {"rev": 1, "item": dict(a, nome="A2")})
        self.falha(409, "salvar", {"rev": 1, "item": dict(b, nome="B2")})
        for rev in (None, True, "3", 1.0):
            self.falha(409, "salvar", {"rev": rev, "item": dict(b, nome="B2")})
        self.falha(409, "salvar", {"item": dict(b, nome="B2")})
        self.assertEqual(self.item(b["id"])["nome"], "B")

    def test_entradas_ruins(self):
        for corpo in ({}, {"item": "x"}, {"item": []}):
            self.falha(400, "salvar", corpo)
        self.falha(404, "salvar", {"item": {"id": "../x"}})
        self.falha(404, "salvar", {"rev": 0, "item": {"id": "nao-existe"}})
        self.assertFalse(self.arquivo().exists())

    def test_limite_de_itens(self):
        with mock.patch.object(api, "MAX_ITENS", 2):
            self.novo()
            self.novo()
            with self.assertRaises(Exception) as e:
                self.novo()
        self.assertEqual(e.exception.status, 400)
        self.assertEqual(api.MAX_ITENS, 3000)

    def test_historico_tem_teto_e_guarda_o_cadastro(self):
        _, it = self.novo()
        with mock.patch.object(api, "MAX_HIST", 3):
            for n, nome in enumerate(["Pintura", "Corte", "Pintura", "Corte"]):
                self.post("mover", {"rev": n + 1, "id": it["id"], "local": self.local(nome)})
        h = self.item(it["id"])["hist"]
        self.assertEqual([x["texto"] for x in h],
                         ["Cadastrado", "Movido de Corte para Pintura", "Movido de Pintura para Corte"])
        self.assertEqual(api.MAX_HIST, 200)


class MoverTests(Base):
    def test_move_e_registra(self):
        _, it = self.novo(resp="Ana", pos="P1")
        out = self.post("mover", {"rev": 1, "id": it["id"], "local": self.local("Pintura"), "pos": "Cabine",
                                  "resp": "Rui", "motivo": "layout"}, COMUM)
        novo = self.item(it["id"])
        self.assertEqual((out["rev"], novo["local"], novo["pos"], novo["resp"], novo["_rv"]),
                         (2, self.local("Pintura"), "Cabine", "Rui", 2))
        self.assertEqual((novo["hist"][-1]["texto"], novo["hist"][-1]["detalhe"], novo["hist"][-1]["por"]),
                         ("Movido de Corte para Pintura", "layout", "Ana"))

    def test_so_a_posicao(self):
        _, it = self.novo(pos="P1")
        self.post("mover", {"rev": 1, "id": it["id"], "local": it["local"], "pos": "P2"})
        self.assertEqual(self.item(it["id"])["hist"][-1]["texto"], "Mudou de posição em Corte")

    def test_recusa(self):
        _, it = self.novo(pos="P1")
        self.falha(400, "mover", {"rev": 1, "id": it["id"], "local": it["local"], "pos": "P1"}, trecho="já está")
        self.falha(400, "mover", {"rev": 1, "id": it["id"], "local": "nenhum"})
        self.falha(400, "mover", {"rev": 1, "id": it["id"], "local": self.local("Pintura"), "motivo": "m" * 121})
        self.falha(409, "mover", {"rev": 0, "id": it["id"], "local": self.local("Pintura")})
        self.assertEqual(self.item(it["id"])["_rv"], 1)


class SituacaoTests(Base):
    def test_manutencao_ida_e_volta(self):
        _, it = self.novo()
        self.post("manutencao", {"rev": 1, "id": it["id"], "em": True, "motivo": "correia"}, COMUM)
        self.assertEqual(self.item(it["id"])["sit"], "manut")
        self.post("manutencao", {"rev": 2, "id": it["id"], "em": False}, COMUM)
        novo = self.item(it["id"])
        self.assertEqual(novo["sit"], "uso")
        self.assertEqual([(h["texto"], h["detalhe"]) for h in novo["hist"][1:]],
                         [("Enviado para manutenção", "correia"), ("Voltou da manutenção", "")])

    def test_manutencao_recusa(self):
        _, it = self.novo()
        for em in (None, "sim", 1):
            self.falha(400, "manutencao", {"rev": 1, "id": it["id"], "em": em})
        self.falha(400, "manutencao", {"rev": 1, "id": it["id"], "em": False})   # não está em manutenção
        self.post("manutencao", {"rev": 1, "id": it["id"], "em": True})
        self.falha(400, "manutencao", {"rev": 2, "id": it["id"], "em": True})

    def test_baixa_e_reativar(self):
        _, it = self.novo()
        self.falha(403, "baixa", {"rev": 1, "id": it["id"], "motivo": "queimou"}, COMUM)
        self.falha(400, "baixa", {"rev": 1, "id": it["id"], "motivo": "  "}, ADMIN)
        self.post("baixa", {"rev": 1, "id": it["id"], "motivo": "queimou"}, ADMIN)
        self.assertEqual(self.item(it["id"])["sit"], "baixado")
        self.falha(400, "baixa", {"rev": 2, "id": it["id"], "motivo": "de novo"}, ADMIN)
        self.falha(400, "manutencao", {"rev": 2, "id": it["id"], "em": True})
        self.falha(400, "mover", {"rev": 2, "id": it["id"], "local": self.local("Pintura")})
        self.falha(403, "reativar", {"rev": 2, "id": it["id"]}, COMUM)
        self.post("reativar", {"rev": 2, "id": it["id"]})
        novo = self.item(it["id"])
        self.assertEqual(novo["sit"], "parado")
        self.assertEqual([h["texto"] for h in novo["hist"][1:]], ["Baixado", "Reativado"])
        self.falha(400, "reativar", {"rev": 3, "id": it["id"]})

    def test_editar_item_baixado_nao_tira_a_baixa(self):
        _, it = self.novo()
        self.post("baixa", {"rev": 1, "id": it["id"], "motivo": "x"})
        self.post("salvar", {"rev": 2, "item": dict(it, nome="Outro", sit="uso")}, COMUM)
        novo = self.item(it["id"])
        self.assertEqual((novo["nome"], novo["sit"]), ("Outro", "baixado"))

    def test_excluir(self):
        _, it = self.novo()
        _, outro = self.novo(nome="Fica")
        self.post("anexo/enviar", {"id": it["id"], "classe": "foto", "nome": "a.jpg", "dados": b64(JPG)})
        arq = list((self.data / "inventario-anexos").iterdir())
        self.assertEqual(len(arq), 1)
        self.falha(403, "excluir", {"rev": 3, "id": it["id"]}, COMUM)
        self.falha(409, "excluir", {"rev": 2, "id": it["id"]})   # o anexo mudou o item na rev 3
        out = self.post("excluir", {"rev": 3, "id": it["id"]}, ADMIN)
        self.assertEqual([i["id"] for i in out["itens"]], [outro["id"]])
        self.assertFalse(arq[0].exists())


class LocalTests(Base):
    def test_cria_e_renomeia(self):
        out = self.post("local/salvar", {"local": {"nome": " Expedição 2 "}}, COMUM)
        novo = out["locais"][-1]
        self.assertEqual((out["rev"], novo["nome"], novo["_rv"], len(out["locais"])), (1, "Expedição 2", 1, 8))
        out = self.post("local/salvar", {"rev": 1, "local": {"id": novo["id"], "nome": "Docas"}})
        self.assertEqual(out["locais"][-1]["nome"], "Docas")

    def test_nome_repetido_vazio_longo_e_conflito(self):
        self.falha(409, "local/salvar", {"local": {"nome": "corte"}})
        for nome in ("", "a" * 41, 5):
            self.falha(400, "local/salvar", {"local": {"nome": nome}})
        self.falha(400, "local/salvar", {"local": "x"})
        self.falha(404, "local/salvar", {"rev": 0, "local": {"id": "nada", "nome": "Y"}})
        ident = self.local()
        self.post("local/salvar", {"rev": 0, "local": {"id": ident, "nome": "Corte A"}})
        self.falha(409, "local/salvar", {"rev": 0, "local": {"id": ident, "nome": "Corte B"}})
        self.post("local/salvar", {"rev": 1, "local": {"id": ident, "nome": "CORTE A"}})   # só a caixa: pode

    def test_limite_de_locais(self):
        with mock.patch.object(api, "MAX_LOCAIS", 8):
            self.post("local/salvar", {"local": {"nome": "Oito"}})
            self.falha(400, "local/salvar", {"local": {"nome": "Nove"}})
        self.assertEqual(api.MAX_LOCAIS, 100)

    def test_apagar_so_vazio_e_so_quem_pode(self):
        _, it = self.novo()
        self.falha(403, "local/apagar", {"rev": 1, "id": self.local("Pintura")}, COMUM)
        self.falha(400, "local/apagar", {"rev": 1, "id": it["local"]}, ADMIN, trecho="item")
        out = self.post("local/apagar", {"rev": 1, "id": self.local("Pintura")}, ADMIN)
        self.assertNotIn("Pintura", [x["nome"] for x in out["locais"]])
        self.falha(404, "local/apagar", {"rev": 2, "id": "nada"}, ADMIN)


class AnexoTests(Base):
    def enviar(self, iid, dados=JPG, classe="foto", nome="a.jpg", ctx=MAQUINA):
        return self.post("anexo/enviar", {"id": iid, "classe": classe, "nome": nome, "dados": b64(dados)}, ctx)

    def test_envia_le_e_apaga(self):
        _, it = self.novo()
        out = self.enviar(it["id"], ctx=COMUM)
        foto = self.item(it["id"])["fotos"][0]
        self.assertEqual((out["rev"], foto["nome"], foto["tipo"], foto["bytes"]), (2, "a.jpg", "jpg", len(JPG)))
        self.assertRegex(foto["id"], r"^a[0-9a-f]{16}$")
        self.assertEqual((self.data / "inventario-anexos" / (foto["id"] + ".jpg")).read_bytes(), JPG)
        lido = api.handle("GET", "anexo/" + foto["id"], {}, COMUM)
        self.assertEqual((lido["nome"], lido["tipo"], base64.b64decode(lido["dados"])), ("a.jpg", "jpg", JPG))
        self.falha(403, "anexo/apagar", {"rev": 2, "id": it["id"], "aid": foto["id"]}, COMUM)
        self.post("anexo/apagar", {"rev": 2, "id": it["id"], "aid": foto["id"]}, ADMIN)
        self.assertEqual(self.item(it["id"])["fotos"], [])
        self.assertEqual(list((self.data / "inventario-anexos").iterdir()), [])
        self.falha(404, "anexo/" + foto["id"], {}, method="GET")

    def test_documento_pdf(self):
        _, it = self.novo()
        self.enviar(it["id"], PDF, "doc", "nota.pdf")
        self.assertEqual(self.item(it["id"])["docs"][0]["tipo"], "pdf")
        self.enviar(it["id"], PNG, "doc", "x.png")
        self.assertEqual(self.item(it["id"])["docs"][1]["tipo"], "png")

    def test_recusa(self):
        _, it = self.novo()
        envio = lambda **k: {"id": it["id"], "classe": "foto", "nome": "a.jpg", "dados": b64(JPG), **k}  # noqa: E731
        self.falha(400, "anexo/enviar", envio(classe="video"))
        self.falha(400, "anexo/enviar", envio(dados="!!!"))
        self.falha(400, "anexo/enviar", envio(dados=""))
        self.falha(400, "anexo/enviar", envio(dados=7))
        self.falha(400, "anexo/enviar", envio(nome=""))
        self.falha(400, "anexo/enviar", envio(nome="n" * 121))
        self.falha(400, "anexo/enviar", envio(dados=b64(b"MZ executavel")))
        self.falha(400, "anexo/enviar", envio(dados=b64(PDF)), trecho="foto")   # PDF não é foto
        self.falha(404, "anexo/enviar", envio(id="nada"))
        self.falha(404, "anexo/aaaaaaaaaaaaaaaaa", {}, method="GET")
        self.falha(404, "anexo/..%2f..%2fstore", {}, method="GET")
        self.assertFalse((self.data / "inventario-anexos").exists())

    def test_tamanho_dos_dois_lados(self):
        _, it = self.novo()
        self.assertEqual((anexos.FOTO_MAX, anexos.DOC_MAX, anexos.COTA, anexos.POR_ITEM),
                         (5 * 1024 * 1024, 10 * 1024 * 1024, 150 * 1024 * 1024, 5))
        with mock.patch.object(anexos, "FOTO_MAX", len(JPG)), mock.patch.object(anexos, "DOC_MAX", len(PDF)):
            self.enviar(it["id"], JPG)
            self.falha(413, "anexo/enviar", {"id": it["id"], "classe": "foto", "nome": "a", "dados": b64(JPG + b"x")})
            self.enviar(it["id"], PDF, "doc")
            self.falha(413, "anexo/enviar", {"id": it["id"], "classe": "doc", "nome": "a", "dados": b64(PDF + b"x")})

    def test_quantidade_por_item_e_cota(self):
        _, it = self.novo()
        with mock.patch.object(anexos, "POR_ITEM", 1):
            self.enviar(it["id"])
            with self.assertRaises(Exception) as e:
                self.enviar(it["id"])
            self.assertEqual(e.exception.status, 400)
            self.enviar(it["id"], PDF, "doc")   # a contagem é por tipo de lista
        with mock.patch.object(anexos, "COTA", len(JPG) + len(PDF) + len(PNG)):
            self.enviar(it["id"], PNG)
            with self.assertRaises(Exception) as e:
                self.enviar(it["id"], PNG)
            self.assertEqual(e.exception.status, 413)
        self.assertEqual(len(list((self.data / "inventario-anexos").iterdir())), 3)

    def test_falha_ao_gravar_o_cadastro_nao_deixa_arquivo_solto(self):
        _, it = self.novo()
        with mock.patch.object(api.store, "atomic_write", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                self.enviar(it["id"])
        self.assertEqual(list((self.data / "inventario-anexos").iterdir()), [])
        self.assertEqual(self.item(it["id"])["fotos"], [])

    def test_falha_ao_gravar_a_exclusao_mantem_o_arquivo(self):
        _, it = self.novo()
        self.enviar(it["id"])
        aid = self.item(it["id"])["fotos"][0]["id"]
        with mock.patch.object(api.store, "atomic_write", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                self.post("anexo/apagar", {"rev": 2, "id": it["id"], "aid": aid})
            with self.assertRaises(OSError):
                self.post("excluir", {"rev": 2, "id": it["id"]})
        self.assertTrue((self.data / "inventario-anexos" / (aid + ".jpg")).exists())

    def test_anexo_de_outro_item_nao_e_apagado(self):
        _, a = self.novo()
        _, b = self.novo()
        self.enviar(a["id"])
        aid = self.item(a["id"])["fotos"][0]["id"]
        self.falha(404, "anexo/apagar", {"rev": 3, "id": b["id"], "aid": aid})
        self.assertEqual(len(self.item(a["id"])["fotos"]), 1)

    def test_arquivo_sumido_do_disco(self):
        _, it = self.novo()
        self.enviar(it["id"])
        aid = self.item(it["id"])["fotos"][0]["id"]
        (self.data / "inventario-anexos" / (aid + ".jpg")).unlink()
        self.falha(404, "anexo/" + aid, {}, method="GET")
        self.post("anexo/apagar", {"rev": 2, "id": it["id"], "aid": aid})   # o registro ainda sai


class DanoTests(Base):
    def test_arquivo_estragado_nao_e_sobrescrito(self):
        for ruim in ("{quebrado", "[1]", '{"rev": 1}', '{"rev": "1", "itens": [], "locais": []}',
                     '{"rev": 1, "itens": [7], "locais": []}', '{"rev": 1, "itens": [], "locais": [7]}',
                     '{"rev": 1, "itens": {}, "locais": []}'):
            self.arquivo().write_text(ruim, encoding="utf-8")
            self.falha(503, "", {}, method="GET")
            self.falha(503, "local/salvar", {"local": {"nome": "Z"}})
            self.assertEqual(self.arquivo().read_text(encoding="utf-8"), ruim)


class FrasesTests(Base):
    def frase(self, status, esperado, rota, corpo, ctx=MAQUINA, method="POST"):
        with self.assertRaises(Exception) as e:
            api.handle(method, rota, corpo, ctx)
        self.assertEqual((getattr(e.exception, "status", None), str(e.exception)), (status, esperado))

    def test_frases_das_recusas(self):
        out, it = self.novo()
        rev, iid = out["rev"], it["id"]
        loc = it["local"]
        self.frase(404, "Caminho do inventário desconhecido.", "nada", {})
        self.frase(403, "Só o computador principal ou um administrador pode fazer isso.", "excluir",
                   {"id": iid, "rev": rev}, COMUM)
        self.frase(404, "Item não encontrado.", "mover", {"id": "nao", "rev": rev})
        self.frase(404, "Item não encontrado.", "salvar", {"item": {"id": "nao"}, "rev": rev})
        self.frase(409, "Alterado em outro aparelho. A tela foi atualizada; confira e repita.", "excluir",
                   {"id": iid, "rev": rev - 1})
        self.frase(400, "Item inválido.", "salvar", {"item": 3})
        self.frase(409, "Já existe um item com o código PM-0001.", "salvar",
                   {"item": {**it, "id": None, "cod": "PM-0001"}})
        self.frase(400, "O item já está nesse lugar.", "mover", {"id": iid, "rev": rev, "local": loc})
        self.frase(400, "Posição passa de 60 caracteres.", "mover",
                   {"id": iid, "rev": rev, "local": loc, "pos": "a" * 61})
        self.frase(400, "Responsável passa de 60 caracteres.", "mover",
                   {"id": iid, "rev": rev, "local": loc, "resp": "a" * 61})
        self.frase(400, "Motivo passa de 120 caracteres.", "baixa", {"id": iid, "rev": rev, "motivo": "a" * 121})
        self.frase(400, "O item já está nessa situação.", "manutencao", {"id": iid, "rev": rev, "em": False})
        self.frase(400, "O item não está baixado.", "reativar", {"id": iid, "rev": rev})
        self.frase(404, "Arquivo não encontrado.", "anexo/apagar", {"id": iid, "rev": rev, "aid": "x"})
        self.frase(404, "Arquivo não encontrado.", "anexo/x", {}, method="GET")
        self.frase(400, "Tipo de anexo inválido.", "anexo/enviar", {"id": iid, "classe": "x"})
        self.frase(404, "Item não encontrado.", "anexo/enviar", {"id": "nao", "classe": "doc"})
        self.frase(400, "Nome do arquivo passa de 120 caracteres.", "anexo/enviar",
                   {"id": iid, "classe": "doc", "nome": "a" * 121, "dados": b64(PDF)})
        baixado = self.post("baixa", {"id": iid, "rev": rev, "motivo": "quebrou"})
        self.frase(400, "O item está baixado. Reative antes.", "mover",
                   {"id": iid, "rev": baixado["rev"], "local": loc})

    def test_frases_dos_locais_e_limites(self):
        out, it = self.novo()
        loc = it["local"]
        self.frase(400, "Local inválido.", "local/salvar", {"local": 3})
        self.frase(400, "Nome do local passa de 40 caracteres.", "local/salvar", {"local": {"nome": "a" * 41}})
        self.frase(404, "Local não encontrado.", "local/salvar", {"local": {"id": "x", "nome": "Z"}, "rev": 1})
        self.frase(404, "Local não encontrado.", "local/apagar", {"id": "x", "rev": 1})
        self.frase(409, "Já existe um local com esse nome.", "local/salvar", {"local": {"nome": "corte"}})
        self.frase(400, "Há item neste local. Mova-o antes de apagar.", "local/apagar",
                   {"id": loc, "rev": out["rev"]})
        with mock.patch.object(api, "MAX_ITENS", 1), mock.patch.object(api, "MAX_LOCAIS", 7):
            self.frase(400, "Limite de itens atingido.", "salvar", {"item": {**it, "id": None, "cod": ""}})
            self.frase(400, "Limite de locais atingido.", "local/salvar", {"local": {"nome": "Z"}})
        with mock.patch.object(anexos, "POR_ITEM", 0):
            self.frase(400, "No máximo 0 por item.", "anexo/enviar", {"id": it["id"], "classe": "doc"})

    def test_frase_do_arquivo_ilegivel(self):
        self.arquivo().write_text("{x", encoding="utf-8")
        self.frase(503, "Dados do inventário ilegíveis.", "", {}, method="GET")


class RegrasFinasTests(Base):
    def test_ids_e_locais_de_partida(self):
        self.assertEqual({x["_rv"] for x in self.get()["locais"]}, {0})
        out, it = self.novo()
        self.assertRegex(it["id"], r"^it[0-9a-f]{16}$")
        locais = self.post("local/salvar", {"local": {"nome": "Z"}})["locais"]
        self.assertRegex(locais[-1]["id"], r"^loc[0-9a-f]{16}$")

    def test_registro_sem_revisao_aceita_revisao_zero(self):
        self.arquivo().write_text(json.dumps({"rev": 0, "itens": [], "locais": [{"id": "a", "nome": "A"}]}),
                                  encoding="utf-8")
        out = self.post("local/salvar", {"rev": 0, "local": {"id": "a", "nome": "B"}})
        self.assertEqual(out["locais"][0]["nome"], "B")

    def test_historico_assina_pelo_usuario_sem_nome(self):
        _, it = self.novo({**COMUM, "nome": None})
        self.assertEqual(it["hist"][0]["por"], "ana")

    def test_historico_no_teto_guarda_o_cadastro_e_tira_so_o_mais_antigo(self):
        with mock.patch.object(api, "MAX_HIST", 3):
            out, it = self.novo()
            for n in range(3):
                out = self.post("manutencao", {"id": it["id"], "rev": out["rev"], "em": n % 2 == 0,
                                               "motivo": "m%d" % n})
        hist = self.item(it["id"])["hist"]
        self.assertEqual([h["detalhe"] for h in hist], ["", "m1", "m2"])
        self.assertEqual(hist[0]["texto"], "Cadastrado")

    def test_mudanca_pela_edicao_sai_sem_motivo_e_local_apagado_tem_nome(self):
        out, it = self.novo()
        doc = json.loads(self.arquivo().read_text(encoding="utf-8"))
        doc["itens"][0]["local"] = "sumiu"
        self.arquivo().write_text(json.dumps(doc), encoding="utf-8")
        out = self.post("salvar", {"rev": out["rev"], "item": {**it, "local": self.local("Pintura")}})
        ultima = self.item(it["id"])["hist"][-1]
        self.assertEqual((ultima["texto"], ultima["detalhe"]), ("Movido de local removido para Pintura", ""))

    def test_editar_item_baixado_mantem_a_baixa(self):
        out, it = self.novo()
        out = self.post("baixa", {"id": it["id"], "rev": out["rev"], "motivo": "quebrou"})
        self.post("salvar", {"rev": out["rev"], "item": {**it, "sit": "baixado", "nome": "Serra velha"}})
        depois = self.item(it["id"])
        self.assertEqual((depois["nome"], depois["sit"]), ("Serra velha", "baixado"))


class DocumentoTests(Base):
    def enviar(self):
        _, it = self.novo()
        out = self.post("anexo/enviar", {"id": it["id"], "classe": "doc", "nome": "nota.pdf", "dados": b64(PDF)})
        return out, self.item(it["id"]), self.item(it["id"])["docs"][0]

    def arquivos(self):
        return list((self.data / anexos.PASTA).glob("*"))

    def test_le_o_documento(self):
        _, _, doc = self.enviar()
        lido = api.handle("GET", "anexo/" + doc["id"], {}, MAQUINA)
        self.assertEqual((lido["id"], lido["nome"], lido["tipo"]), (doc["id"], "nota.pdf", "pdf"))

    def test_apagar_o_documento_remove_o_arquivo_e_marca_a_revisao(self):
        out, it, doc = self.enviar()
        out = self.post("anexo/apagar", {"id": it["id"], "rev": out["rev"], "aid": doc["id"]})
        depois = self.item(it["id"])
        self.assertEqual((depois["docs"], depois["_rv"], self.arquivos()), ([], out["rev"], []))

    def test_excluir_o_item_remove_o_documento(self):
        out, it, _ = self.enviar()
        self.post("excluir", {"id": it["id"], "rev": out["rev"]})
        self.assertEqual(self.arquivos(), [])

    def test_gravacao_que_falha_nao_deixa_documento_solto(self):
        _, it = self.novo()
        with mock.patch.object(api.store, "atomic_write", side_effect=OSError("cheio")):
            with self.assertRaises(OSError):
                self.post("anexo/enviar", {"id": it["id"], "classe": "doc", "nome": "n.pdf", "dados": b64(PDF)})
        self.assertEqual(self.arquivos(), [])


class ArquivoLimitesTests(Base):
    def frase(self, status, esperado, fn, *args):
        with self.assertRaises(Exception) as e:
            fn(*args)
        self.assertEqual((getattr(e.exception, "status", None), str(e.exception)), (status, esperado))

    def test_frases_do_arquivo(self):
        grande = b64(b"%PDF-" + b"x" * (5 * 1024 * 1024))
        self.frase(413, "Arquivo maior que 5 MB.", anexos.decodificar, grande, "foto")
        self.frase(413, "Arquivo maior que 10 MB.", anexos.decodificar, "A" * 15_000_000, "doc")
        self.frase(400, "Arquivo inválido.", anexos.decodificar, "", "doc")
        self.frase(400, "Arquivo inválido.", anexos.decodificar, b64(PNG) + "!!!!", "doc")
        self.frase(400, "Envie uma foto JPG ou PNG.", anexos.decodificar, b64(PDF), "foto")
        self.frase(400, "Envie PDF, JPG ou PNG.", anexos.decodificar, b64(b"outro"), "doc")

    def test_texto_longo_e_recusado_antes_de_decodificar(self):
        with mock.patch.object(anexos, "FOTO_MAX", 30):
            self.frase(413, "Arquivo maior que 0 MB.", anexos.decodificar, "!" * 41, "foto")
            self.frase(400, "Arquivo inválido.", anexos.decodificar, "!" * 40, "foto")

    def test_frase_da_cota(self):
        with mock.patch.object(anexos, "COTA", 2 * 1024 * 1024):
            self.frase(413, "O espaço para fotos e documentos acabou (2 MB).", anexos.salvar,
                       b"x" * (2 * 1024 * 1024 + 1), "pdf")

    def test_apagar_o_que_ja_sumiu_nao_reclama(self):
        anexos.apagar("a" + "0" * 16, "pdf")

    def test_nome_conferido_antes_de_virar_caminho(self):
        for aid, tipo in (("../x", "pdf"), ("a" + "0" * 16, "exe"), (None, "pdf")):
            self.frase(404, "Arquivo não encontrado.", anexos.ler, aid, tipo)
        self.frase(404, "Arquivo não encontrado.", anexos.ler, "a" + "0" * 16, "pdf")


class AreasBase(Base):
    def cadastrar(self, area, cat, ctx=MAQUINA, corpo=None, **mais):
        row = {"area": area, "nome": cat, "cat": cat, "local": self.local("Escritório"), "cond": "novo",
               "valor": 1000, **mais}
        out = self.post("salvar", {"item": row, **(corpo or {})}, ctx)
        return self.item(out["id"])

    def comp(self, **mais):
        return self.cadastrar("pc", "Desktop", resp="Ana", **mais)

    def peca(self, tipo="Placa de vídeo", sit="novo", **mais):
        return self.cadastrar("ti", tipo, sit=sit, **mais)

    def rev(self):
        return self.get()["rev"]

    def mexer(self, comp, slot, ctx=MAQUINA, **corpo):
        return self.post("peca", {"rev": self.rev(), "id": comp["id"], "slot": slot, **corpo}, ctx)

    def recusa_peca(self, trecho, comp, slot, status=400, **corpo):
        antes = self.arquivo().read_text(encoding="utf-8")
        self.falha(status, "peca", {"rev": self.rev(), "id": comp["id"], "slot": slot, **corpo}, trecho=trecho)
        self.assertEqual(self.arquivo().read_text(encoding="utf-8"), antes)   # recusa não grava nada

    def montado(self):
        comp, peca = self.comp(), self.peca()
        self.mexer(comp, "video", nova=peca["id"])
        return self.item(comp["id"]), self.item(peca["id"])

    def textos(self, item):
        return [h["texto"] for h in self.item(item["id"])["hist"]]


class AreasTests(AreasBase):
    def test_vista_traz_o_que_a_tela_precisa(self):
        v = self.get()
        self.assertEqual(v["proximos"], {"geral": "PM-0001", "ti": "TI-0001", "pc": "PC-0001"})
        self.assertEqual(v["categorias_pc"], ["Desktop", "Notebook", "Servidor", "All-in-one"])
        self.assertEqual(v["tipos_ti"]["Impressora"], {"campos": ["tecnologia", "conexao"], "rede": True})
        self.assertEqual(v["rotulos"]["espec"], "Especificação")
        self.assertEqual(v["slots"][4], {"id": "video", "nome": "Placa de vídeo", "tipo": "Placa de vídeo"})
        self.assertEqual([s["id"] for s in v["slots"]],
                         ["cpu", "placa", "ram1", "ram2", "video", "fonte", "disco1", "disco2"])

    def test_cada_area_tem_a_sua_sequencia(self):
        _, geral = self.novo()
        codigos = [geral["cod"], self.peca()["cod"], self.comp()["cod"], self.peca()["cod"]]
        self.assertEqual(codigos, ["PM-0001", "TI-0001", "PC-0001", "TI-0002"])
        self.assertEqual((geral["area"], geral["qtd"]), ("geral", 1))

    def test_area_nao_muda_depois_do_cadastro(self):
        peca = self.peca("Monitor", tela="24")
        self.post("salvar", {"rev": self.rev(), "item": dict(peca, area="pc", tela="27")})
        novo = self.item(peca["id"])
        self.assertEqual((novo["area"], novo["tela"]), ("ti", "27"))

    def test_area_invalida(self):
        for area in ("outra", "", 3, ["ti"], None):
            self.falha(400, "salvar", {"item": {"area": area, "nome": "x"}}, trecho="Área")

    def test_cadastro_antigo_sem_area_e_item_da_fabrica(self):
        _, it = self.novo()
        doc = json.loads(self.arquivo().read_text(encoding="utf-8"))
        del doc["itens"][0]["area"]
        del doc["itens"][0]["qtd"]
        self.arquivo().write_text(json.dumps(doc), encoding="utf-8")
        self.post("salvar", {"rev": self.rev(), "item": dict(it, nome="Antigo", qtd=None, area="ti")})
        novo = self.item(it["id"])
        self.assertEqual((novo["nome"], novo.get("area", "geral"), novo["qtd"]), ("Antigo", "geral", 1))


class MontagemTests(AreasBase):
    def test_instalar_liga_a_peca_ao_computador(self):
        comp, peca = self.comp(), self.peca(pos="Prateleira")
        out = self.mexer(comp, "video", COMUM, nova=peca["id"])
        novo = self.item(peca["id"])
        self.assertEqual(out["id"], comp["id"])
        self.assertEqual((novo["pc"], novo["slot"], novo["sit"], novo["resp"], novo["pos"], novo["local"]),
                         (comp["id"], "video", "uso", "Ana", "", comp["local"]))
        self.assertEqual((novo["_rv"], self.item(comp["id"])["_rv"]), (out["rev"], out["rev"]))
        self.assertEqual(self.textos(peca)[-1], "Instalada no PC-0001")
        self.assertEqual(self.textos(comp)[-1], "Placa de vídeo instalada: TI-0001 Placa de vídeo")

    def test_do_lote_sai_uma_unidade_sem_perder_centavo(self):
        comp = self.comp()
        lote = self.peca("Memória RAM", qtd=3, valor=1000, espec="8 GB")
        self.mexer(comp, "ram1", nova=lote["id"])
        resto = self.item(lote["id"])
        unidade = next(i for i in self.get()["itens"] if i.get("pc") == comp["id"])
        self.assertEqual((resto["qtd"], resto["valor"], resto.get("pc"), resto["sit"]), (2, 667, None, "novo"))
        self.assertEqual((unidade["qtd"], unidade["valor"], unidade["cod"], unidade["espec"], unidade["area"]),
                         (1, 333, "TI-0002", "8 GB", "ti"))
        self.assertEqual(self.textos(unidade), ["Cadastrado", "Instalada no PC-0001"])
        self.assertEqual(self.textos(lote)[-1], "Saiu uma unidade do lote: TI-0002")

    def test_lote_no_limite_de_itens_nao_grava(self):
        comp = self.comp()
        lote = self.peca("Memória RAM", qtd=2)
        with mock.patch.object(api, "MAX_ITENS", 2):
            self.recusa_peca("Limite", comp, "ram1", nova=lote["id"])

    def test_so_entra_peca_certa_e_do_estoque(self):
        comp = self.comp()
        monitor = self.cadastrar("ti", "Monitor", sit="novo")
        _, item = self.novo()
        self.recusa_peca("tipo Placa de vídeo", comp, "video", nova=monitor["id"])
        self.recusa_peca("tipo Placa de vídeo", comp, "video", nova=item["id"])
        for sit in ("uso", "aguarda", "manut", "parado", "lixo"):
            self.recusa_peca("não está no estoque", comp, "video", nova=self.peca(sit=sit)["id"])
        usada = self.peca(sit="usado")
        self.mexer(comp, "video", nova=usada["id"])
        self.recusa_peca("não está no estoque", self.comp(), "video", nova=usada["id"])

    def test_pedidos_invalidos(self):
        comp, peca = self.comp(), self.peca()
        for slot in ("x", None, 3, ["video"]):
            self.recusa_peca("Posição de peça", comp, slot, nova=peca["id"])
        self.recusa_peca("Escolha a peça", comp, "video")
        self.recusa_peca("Escolha um computador", peca, "video", nova=peca["id"])
        self.recusa_peca("Computador não encontrado", {"id": "nao"}, "video", 404, nova=peca["id"])
        self.recusa_peca("Peça não encontrado", comp, "video", 404, nova="nao")

    def test_conflito_com_outro_aparelho(self):
        comp, peca = self.comp(), self.peca()
        antes = self.rev()
        self.post("salvar", {"rev": antes, "item": dict(peca, nome="Mexida")})
        self.falha(409, "peca", {"rev": antes, "id": comp["id"], "slot": "video", "nova": peca["id"]})
        comp, velha = self.montado()
        antes = self.rev()
        self.post("salvar", {"rev": antes, "item": dict(velha, nome="Mexida")})
        self.falha(409, "peca", {"rev": antes, "id": comp["id"], "slot": "video", "destino": "estoque"})

    def test_computador_novo_ja_com_pecas_do_mesmo_lote(self):
        lote = self.peca("Memória RAM", qtd=2)
        comp = self.cadastrar("pc", "Desktop", corpo={"rev": self.rev(), "pecas": {"ram1": lote["id"],
                                                                                    "ram2": lote["id"]}})
        pecas = {i["slot"]: i for i in self.get()["itens"] if i.get("pc") == comp["id"]}
        self.assertEqual(set(pecas), {"ram1", "ram2"})
        self.assertEqual(pecas["ram2"]["id"], lote["id"])   # a última unidade é o próprio cadastro

    def test_computador_novo_com_peca_ruim_nao_e_gravado(self):
        unica = self.peca("Memória RAM")
        base = {"area": "pc", "nome": "PC", "cat": "Desktop", "local": self.local(), "cond": "novo", "valor": 0}
        antes = self.arquivo().read_text(encoding="utf-8")
        for corpo in ({"rev": self.rev(), "pecas": {"ram1": unica["id"], "ram2": unica["id"]}},
                      {"rev": self.rev(), "pecas": {"nada": unica["id"]}},
                      {"rev": self.rev(), "pecas": ["x"]}):
            self.falha(400, "salvar", {"item": base, **corpo})
        self.falha(409, "salvar", {"item": base, "rev": 0, "pecas": {"ram1": unica["id"]}})
        self.falha(400, "salvar", {"item": {**base, "area": "ti", "cat": "Fonte"}, "rev": self.rev(),
                                   "pecas": {"ram1": unica["id"]}})
        self.assertEqual(self.arquivo().read_text(encoding="utf-8"), antes)

    def test_peca_cadastrada_ja_instalada(self):
        comp = self.comp()
        peca = self.cadastrar("ti", "HD / SSD", sit="lixo",
                              corpo={"rev": self.rev(), "instalar": {"id": comp["id"], "slot": "disco1"}})
        self.assertEqual((peca["pc"], peca["slot"], peca["sit"]), (comp["id"], "disco1", "uso"))
        self.falha(400, "salvar", {"item": {"area": "ti", "nome": "x", "cat": "HD / SSD", "local": self.local(),
                                            "cond": "novo", "valor": 0}, "rev": self.rev(),
                                   "instalar": {"id": comp["id"], "slot": "disco1"}}, trecho="já tem uma peça")
        self.falha(400, "salvar", {"item": {"area": "ti", "nome": "x", "cat": "Fonte", "local": self.local(),
                                            "cond": "novo", "valor": 0}, "instalar": "x"}, trecho="Computador")


class RetiradaTests(AreasBase):
    def test_cada_destino(self):
        for destino, sit, onde in (("estoque", "usado", "Estoque do TI"),
                                   ("aguarda", "aguarda", "Aguardando manutenção"),
                                   ("lixo", "lixo", "Lixo / descarte")):
            comp, peca = self.montado()
            self.mexer(comp, "video", destino=destino, motivo="upgrade")
            novo = self.item(peca["id"])
            self.assertEqual((novo["sit"], novo["pc"], novo["slot"], novo["resp"], novo["local"]),
                             (sit, "", "", "", self.local("Almoxarifado")), destino)
            self.assertNotIn("venda", novo)
            self.assertEqual(self.item(peca["id"])["hist"][-1]["texto"],
                             "Retirada do %s: %s" % (comp["cod"], onde))
            ultima = self.item(comp["id"])["hist"][-1]
            self.assertEqual((ultima["texto"], ultima["detalhe"]),
                             ("Placa de vídeo retirada: %s, %s" % (peca["cod"], onde), "upgrade"))

    def test_para_venda(self):
        comp, peca = self.montado()
        self.mexer(comp, "video", destino="venda", venda={"valor": 123456, "comprador": "Rui"})
        novo = self.item(peca["id"])
        self.assertEqual((novo["sit"], novo["venda"]),
                         ("venda", {"valor": 123456, "comprador": "Rui", "data": ""}))
        self.assertEqual(self.textos(peca)[-1], "Retirada do PC-0001: À venda por R$ 1.234,56")
        comp, peca = self.montado()
        self.mexer(comp, "video", destino="venda", venda={"valor": 5, "vendida": True})
        self.assertEqual(self.item(peca["id"])["sit"], "vendido")
        self.assertTrue(self.textos(peca)[-1].endswith("Vendido por R$ 0,05"))

    def test_destino_e_valor_obrigatorios(self):
        comp, _ = self.montado()
        for destino in (None, "", "outro", ["lixo"]):
            self.recusa_peca("destino", comp, "video", destino=destino)
        self.recusa_peca("dados da venda", comp, "video", destino="venda")
        self.recusa_peca("Valor de venda", comp, "video", destino="venda", venda={"valor": -1})
        self.recusa_peca("Motivo", comp, "video", destino="lixo", motivo="m" * 121)

    def test_retirar_marca_os_dois_e_usa_o_nome_da_posicao(self):
        comp, pente = self.comp(), self.peca("Memória RAM")
        self.mexer(comp, "ram1", nova=pente["id"])
        out = self.mexer(comp, "ram1", destino="estoque")
        self.assertEqual((self.item(comp["id"])["_rv"], self.item(pente["id"])["_rv"]), (out["rev"], out["rev"]))
        self.assertEqual(self.textos(comp)[-1], "Memória 1 retirada: TI-0001, Estoque do TI")

    def test_substituir(self):
        comp, velha = self.montado()
        nova = self.peca()
        self.mexer(comp, "video", nova=nova["id"], destino="lixo")
        self.assertEqual((self.item(velha["id"])["sit"], self.item(nova["id"])["slot"]), ("lixo", "video"))
        self.assertEqual(self.item(velha["id"])["pc"], "")
        self.recusa_peca("destino", comp, "video", nova=self.peca()["id"])
        self.recusa_peca("já está nessa posição", comp, "video", nova=nova["id"], destino="estoque")

    def test_substituir_por_peca_ruim_nao_retira_a_antiga(self):
        comp, _ = self.montado()
        self.recusa_peca("não está no estoque", comp, "video", nova=self.peca(sit="lixo")["id"], destino="estoque")

    def test_sem_almoxarifado_a_peca_fica_onde_o_computador_esta(self):
        comp, peca = self.montado()
        doc = json.loads(self.arquivo().read_text(encoding="utf-8"))
        doc["locais"] = [x for x in doc["locais"] if x["nome"] != "Almoxarifado"]
        self.arquivo().write_text(json.dumps(doc), encoding="utf-8")
        self.mexer(comp, "video", destino="estoque")
        self.assertEqual(self.item(peca["id"])["local"], comp["local"])


class PecaInstaladaTests(AreasBase):
    def test_nao_se_move_baixa_exclui_nem_vende_sozinha(self):
        _, peca = self.montado()
        base = {"rev": self.rev(), "id": peca["id"]}
        for rota, mais in (("mover", {"local": self.local("Pintura")}), ("manutencao", {"em": True}),
                           ("baixa", {"motivo": "x"}), ("excluir", {}), ("venda", {"venda": {"valor": 1}})):
            self.falha(400, rota, {**base, **mais}, trecho="retire do computador")

    def test_computador_com_pecas_nao_sai(self):
        comp, _ = self.montado()
        base = {"rev": self.rev(), "id": comp["id"]}
        for rota, mais in (("baixa", {"motivo": "x"}), ("excluir", {}),
                           ("venda", {"venda": {"valor": 1, "vendida": True}})):
            self.falha(400, rota, {**base, **mais}, trecho="peças instaladas")
        self.post("venda", {**base, "venda": {"valor": 1}})   # anunciar pode
        self.assertEqual(self.item(comp["id"])["sit"], "venda")

    def test_edicao_mantem_ligacao_lugar_e_situacao(self):
        comp, peca = self.montado()
        self.post("salvar", {"rev": self.rev(), "item": dict(peca, nome="GPU", sit="lixo", resp="Zé", qtd=5, pos="Gaveta",
                                                            local=self.local("Pintura"), pc="", slot="")})
        novo = self.item(peca["id"])
        self.assertEqual((novo["nome"], novo["sit"], novo["resp"], novo["qtd"], novo["local"], novo["pc"]),
                         ("GPU", "uso", "Ana", 1, comp["local"], comp["id"]))
        self.assertEqual(novo["pos"], "")
        self.falha(400, "salvar", {"rev": self.rev(), "item": dict(peca, cat="Fonte")}, trecho="mudar o tipo")

    def test_computador_editado_sem_mudar_de_lugar_nao_toca_nas_pecas(self):
        comp, peca = self.montado()
        self.post("salvar", {"rev": self.rev(), "item": dict(comp, nome="Outro nome")})
        self.assertEqual(self.item(peca["id"])["_rv"], peca["_rv"])

    def test_acompanha_o_computador(self):
        comp, peca = self.montado()
        pintura = self.local("Pintura")
        self.post("mover", {"rev": self.rev(), "id": comp["id"], "local": pintura, "resp": "Rui"})
        novo = self.item(peca["id"])
        self.assertEqual((novo["local"], novo["resp"], novo["_rv"]), (pintura, "Rui", self.rev()))
        self.post("salvar", {"rev": self.rev(), "item": dict(self.item(comp["id"]), resp="Bia")})
        self.assertEqual(self.item(peca["id"])["resp"], "Bia")


class SepararTests(AreasBase):
    def separar(self, item, ctx=MAQUINA, **corpo):
        out = self.post("separar", {"rev": self.rev(), "id": item["id"], **corpo}, ctx)
        return out, self.item(out["id"])

    def lote(self, **mais):
        return self.cadastrar("ti", "Cabo / Adaptador", sit="novo", qtd=15, valor=1000, conexao="HDMI", **mais)

    def test_unidades_viram_outro_cadastro(self):
        lote = self.lote()
        out, parte = self.separar(lote, COMUM, qtd=4, sit="lixo", motivo="rompidos")
        resto = self.item(lote["id"])
        self.assertEqual((parte["cod"], parte["area"], parte["qtd"], parte["valor"], parte["sit"], parte["conexao"]),
                         ("TI-0002", "ti", 4, 266, "lixo", "HDMI"))
        self.assertEqual((resto["qtd"], resto["valor"], resto["sit"]), (11, 734, "novo"))
        self.assertEqual((parte["_rv"], resto["_rv"]), (out["rev"], out["rev"]))
        self.assertEqual(self.textos(parte), ["Cadastrado", "Separado de TI-0001: Lixo / descarte"])
        self.assertEqual((resto["hist"][-1]["texto"], resto["hist"][-1]["detalhe"]),
                         ("Separada(s) 4 unidade(s): TI-0002, Lixo / descarte", "rompidos"))

    def test_vale_para_itens_da_fabrica_ate_deixar_uma(self):
        _, item = self.novo(qtd=3, valor=300)
        _, parte = self.separar(item, qtd=2, sit="aguarda")
        self.assertEqual((parte["cod"], parte["area"], parte["qtd"], parte["valor"]), ("PM-0002", "geral", 2, 200))
        self.assertEqual((self.item(item["id"])["qtd"], self.item(item["id"])["valor"]), (1, 100))

    def test_lote_de_duas_se_separa(self):
        _, item = self.novo(qtd=2)
        _, parte = self.separar(item, qtd=1, sit="parado")
        self.assertEqual((parte["qtd"], self.item(item["id"])["qtd"]), (1, 1))

    def test_anuncio_do_lote_nao_vai_junto(self):
        lote = self.lote()
        self.post("venda", {"rev": self.rev(), "id": lote["id"], "venda": {"valor": 5}})
        _, parte = self.separar(lote, qtd=1, sit="usado")
        self.assertNotIn("venda", parte)
        self.assertEqual(self.item(lote["id"])["venda"]["valor"], 5)

    def test_recusas_nao_gravam(self):
        lote, uma = self.lote(), self.peca()
        antes = self.arquivo().read_text(encoding="utf-8")
        base = {"rev": self.rev(), "id": lote["id"], "qtd": 1, "sit": "lixo"}
        for qtd in (0, 15, -1, "2", 1.0, True, None):
            self.falha(400, "separar", {**base, "qtd": qtd}, trecho="de 1 a 14")
        for sit in ("venda", "vendido", "baixado", "x", None):
            self.falha(400, "separar", {**base, "sit": sit}, trecho="status")
        self.falha(400, "separar", {**base, "motivo": "m" * 121}, trecho="Motivo")
        self.falha(400, "separar", {**base, "id": uma["id"]}, trecho="uma unidade")
        self.falha(409, "separar", {**base, "rev": 0})
        self.falha(404, "separar", {**base, "id": "nao"})
        with mock.patch.object(api, "MAX_ITENS", 2):
            self.falha(400, "separar", base, trecho="Limite")
        self.assertEqual(self.arquivo().read_text(encoding="utf-8"), antes)

    def test_baixado_nao_se_separa(self):
        lote = self.lote()
        self.post("baixa", {"rev": self.rev(), "id": lote["id"], "motivo": "x"})
        self.falha(400, "separar", {"rev": self.rev(), "id": lote["id"], "qtd": 1, "sit": "lixo"}, trecho="baixado")


class VendaRotaTests(AreasBase):
    def vender(self, item, ctx=MAQUINA, **venda):
        return self.post("venda", {"rev": self.rev(), "id": item["id"], "venda": venda}, ctx)

    def test_anuncia_vende_e_desfaz(self):
        peca = self.peca()
        self.vender(peca, COMUM, valor=35000)
        self.assertEqual(self.item(peca["id"])["sit"], "venda")
        self.vender(peca, COMUM, valor=30000, comprador="Rui", data="2026-11-05", vendida=True)
        novo = self.item(peca["id"])
        self.assertEqual((novo["sit"], novo["venda"]["valor"], novo["hist"][-1]["texto"], novo["hist"][-1]["detalhe"]),
                         ("vendido", 30000, "Vendido por R$ 300,00", "Rui"))
        for rota, mais in (("mover", {"local": self.local("Pintura")}), ("manutencao", {"em": True}),
                           ("baixa", {"motivo": "x"})):
            self.falha(400, rota, {"rev": self.rev(), "id": peca["id"], **mais}, trecho="vendido")
        self.falha(403, "venda", {"rev": self.rev(), "id": peca["id"], "venda": {"valor": 1}}, COMUM)
        self.falha(403, "salvar", {"rev": self.rev(), "item": dict(novo, sit="usado")}, COMUM)
        self.post("salvar", {"rev": self.rev(), "item": dict(novo, sit="usado")}, ADMIN)
        novo = self.item(peca["id"])
        self.assertEqual((novo["sit"], "venda" in novo), ("usado", False))

    def test_editar_vendido_sem_mudar_a_situacao_mantem_a_venda(self):
        peca = self.peca()
        self.vender(peca, valor=1, vendida=True)
        item = self.item(peca["id"])
        self.post("salvar", {"rev": self.rev(), "item": dict(item, nome="Outra")}, COMUM)
        novo = self.item(peca["id"])
        self.assertEqual((novo["nome"], novo["sit"], novo["venda"]["valor"]), ("Outra", "vendido", 1))
        sem_sit = {k: v for k, v in novo.items() if k != "sit"}
        self.post("salvar", {"rev": self.rev(), "item": sem_sit}, COMUM)
        self.assertEqual(self.item(peca["id"])["sit"], "vendido")

    def test_editar_anuncio_ou_baixado_mantem_os_dados_da_venda(self):
        peca = self.peca()
        self.vender(peca, valor=700)
        self.post("salvar", {"rev": self.rev(), "item": dict(self.item(peca["id"]), nome="Anunciada")}, COMUM)
        novo = self.item(peca["id"])
        self.assertEqual((novo["sit"], novo["venda"]["valor"]), ("venda", 700))
        self.post("baixa", {"rev": self.rev(), "id": peca["id"], "motivo": "x"})
        self.post("salvar", {"rev": self.rev(), "item": dict(self.item(peca["id"]), nome="Baixada")})
        novo = self.item(peca["id"])
        self.assertEqual((novo["sit"], novo["venda"]["valor"]), ("baixado", 700))

    def test_manutencao_e_reativar_apagam_o_anuncio(self):
        peca = self.peca()
        self.vender(peca, valor=1)
        self.post("manutencao", {"rev": self.rev(), "id": peca["id"], "em": True})
        self.assertNotIn("venda", self.item(peca["id"]))
        self.vender(peca, valor=1)
        self.post("baixa", {"rev": self.rev(), "id": peca["id"], "motivo": "x"})
        self.falha(400, "venda", {"rev": self.rev(), "id": peca["id"], "venda": {"valor": 1}}, trecho="baixado")
        self.post("reativar", {"rev": self.rev(), "id": peca["id"]})
        self.assertNotIn("venda", self.item(peca["id"]))

    def test_conflito_e_dados(self):
        peca = self.peca()
        self.falha(409, "venda", {"rev": 0, "id": peca["id"], "venda": {"valor": 1}})
        self.falha(404, "venda", {"rev": self.rev(), "id": "nao", "venda": {"valor": 1}})
        self.falha(400, "venda", {"rev": self.rev(), "id": peca["id"]}, trecho="venda")


if __name__ == "__main__":
    unittest.main()
